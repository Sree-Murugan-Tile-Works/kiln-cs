"""Stage 6: the chat panel talks to the server log and shows Claude's replies."""
import json

from duct_studio.chat import append_message, read_messages


def messages(app):
    return read_messages(app.config["STATE_DIR"])


def send(page, text):
    page.locator("#chat-input").fill(text)
    page.locator("#chat-send").click()
    page.wait_for_function("document.querySelectorAll('#chat-log .msg.user').length > 0")


def test_message_with_selection_view_and_screenshot_reaches_the_log(page, live_server):
    page.wait_for_timeout(300)
    page.evaluate("window.duct.selector.selectById(['flue/outer_-y', 'chimney/end_end'])")
    page.get_by_role("button", name="Half section").click()
    send(page, "Put an inspection door on this wall")
    (message,) = messages(live_server)
    assert message["role"] == "user" and message["text"] == "Put an inspection door on this wall"
    context = message["context"]
    assert context["selection"] == ["flue/outer_-y", "chimney/end_end"]
    assert context["view"]["cuts"] == [{"axis": "y", "position_mm": 0, "keeps": "above"}]
    assert len(context["view"]["camera"]) == 3 and context["view"]["hidden_parts"] == []
    assert open(context["screenshot"], "rb").read(4) == b"\x89PNG"
    assert page.locator("#chat-input").input_value() == ""
    assert "Waiting for Claude" in page.locator("#chat-status").inner_text()


def test_unchecked_attachments_are_left_out(page, live_server):
    page.wait_for_timeout(300)
    page.evaluate("window.duct.selector.selectById(['flue/outer_-y'])")
    for name in ("selection", "sketch", "view", "screenshot"):
        page.locator(f"#att-{name}").uncheck()
    send(page, "just text")
    assert messages(live_server)[0]["context"] == {}


def test_active_sketch_is_attached(page, live_server):
    page.wait_for_timeout(300)
    page.evaluate("window.duct.selector.selectById(['flue/outer_-y'])")
    page.get_by_role("button", name="New sketch on selected face").click()
    page.evaluate("window.duct.sketch.active.shapes.push({type: 'circle', a: 0, b: 0, r: 120})")
    page.locator("#att-screenshot").uncheck()
    send(page, "make this a round hole")
    sketch = messages(live_server)[0]["context"]["sketch"]
    assert sketch["face"] == "flue/outer_-y" and sketch["shapes"] == [{"type": "circle", "a": 0, "b": 0, "r": 120}]


def test_replies_from_claude_appear_without_reloading(page, live_server):
    send(page, "hello")
    append_message(live_server.config["STATE_DIR"], "claude", "I made the door 600 mm wide.\nCheck the front view.")
    page.wait_for_selector("#chat-log .msg.claude", timeout=5000)
    reply = page.locator("#chat-log .msg.claude").inner_text()
    assert "600 mm wide" in reply and "Check the front view" in reply
    assert page.locator("#chat-status").inner_text() == ""
    assert page.locator("#chat-log .msg").count() == 2


def test_history_is_shown_after_a_reload(page, live_server):
    append_message(live_server.config["STATE_DIR"], "user", "earlier question")
    append_message(live_server.config["STATE_DIR"], "claude", "earlier answer")
    page.reload()
    page.wait_for_selector("#chat-log .msg.claude", timeout=5000)
    assert page.locator("#chat-log .msg").count() == 2


def test_empty_message_is_not_sent_and_enter_sends(page, live_server):
    page.locator("#chat-send").click()
    assert messages(live_server) == []
    page.locator("#chat-input").fill("sent with enter")
    page.locator("#chat-input").press("Enter")
    page.wait_for_function("document.querySelectorAll('#chat-log .msg.user').length === 1")
    page.locator("#chat-input").fill("line one")
    page.locator("#chat-input").press("Shift+Enter")
    assert "\n" in page.locator("#chat-input").input_value()
    assert len(messages(live_server)) == 1


def test_html_in_messages_is_shown_as_text(page, live_server):
    append_message(live_server.config["STATE_DIR"], "claude", "<img src=x onerror=\"document.body.dataset.pwned=1\">")
    page.wait_for_selector("#chat-log .msg.claude", timeout=5000)
    page.wait_for_timeout(200)
    assert page.evaluate("document.body.dataset.pwned") is None
    assert "<img" in page.locator("#chat-log .msg.claude").inner_text()


def test_a_message_fetched_twice_is_shown_once(page, live_server):
    append_message(live_server.config["STATE_DIR"], "claude", "only once")
    page.wait_for_selector("#chat-log .msg.claude", timeout=5000)
    page.evaluate("""(async () => { const c = window.duct.chat;
        const data = await (await fetch('/api/chat?after=0')).json();
        data.messages.forEach((m) => c.add(m)); data.messages.forEach((m) => c.add(m)); })()""")
    assert page.locator("#chat-log .msg").count() == 1
