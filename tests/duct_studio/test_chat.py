"""Chat log, API and command line."""
import base64
import io
import json

import pytest

from duct_studio import chat
from duct_studio.chat import ChatError, append_message, describe, main, read_messages

PNG = "data:image/png;base64," + base64.b64encode(
    b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()


def test_messages_get_increasing_numbers_and_survive_reading(tmp_path):
    a = append_message(tmp_path, "user", "  hello  ")
    b = append_message(tmp_path, "claude", "hi")
    assert (a["seq"], b["seq"]) == (1, 2) and a["text"] == "hello"
    assert [m["seq"] for m in read_messages(tmp_path)] == [1, 2]
    assert [m["role"] for m in read_messages(tmp_path, after=1)] == ["claude"]


def test_no_log_means_no_messages(tmp_path):
    assert read_messages(tmp_path) == []


def test_damaged_lines_are_skipped(tmp_path):
    append_message(tmp_path, "user", "one")
    with (tmp_path / chat.CHAT_FILE).open("a", encoding="utf-8") as f:
        f.write("{not json\n")
    append_message(tmp_path, "user", "two")
    assert [m["text"] for m in read_messages(tmp_path)] == ["one", "two"]


@pytest.mark.parametrize("role, text", [("bot", "x"), ("user", ""), ("user", "   "), ("user", None), ("user", "x" * 20001)])
def test_bad_messages_are_rejected(tmp_path, role, text):
    with pytest.raises(ChatError):
        append_message(tmp_path, role, text)
    assert read_messages(tmp_path) == []


def test_screenshot_is_saved_as_a_file(tmp_path):
    message = append_message(tmp_path, "user", "look", screenshot=PNG)
    path = message["context"]["screenshot"]
    assert path.endswith("msg1.png") and open(path, "rb").read().startswith(b"\x89PNG")


@pytest.mark.parametrize("bad", ["data:image/jpeg;base64,AAAA", "data:image/png;base64,@@@@",
                                 "data:image/png;base64," + base64.b64encode(b"not a png").decode(), 5])
def test_bad_screenshots_are_rejected(tmp_path, bad):
    with pytest.raises(ChatError, match="screenshot"):
        append_message(tmp_path, "user", "look", screenshot=bad)
    assert read_messages(tmp_path) == []        # nothing half-written


def test_describe_lists_the_context():
    text = describe({"seq": 3, "role": "user", "text": "add a door", "context": {
        "selection": ["flue/outer_-y"], "screenshot": "x.png",
        "sketch": {"name": "Door", "face": "flue/outer_-y", "shapes": [{"type": "circle", "a": 0, "b": 0, "r": 5}], "note": "n"}}})
    assert "[#3] user: add a door" in text and "flue/outer_-y" in text and "circle" in text and "x.png" in text


def test_api_round_trip(client, app):
    response = client.post("/api/chat", json={"text": "make it taller", "selection": ["chimney/end_end"],
                                              "view": {"camera": [1, 2, 3]}, "screenshot": PNG})
    assert response.status_code == 200
    message = response.get_json()
    assert message["context"]["selection"] == ["chimney/end_end"] and message["context"]["screenshot"]
    client.post("/api/chat/reply", json={"text": "done"})
    messages = client.get("/api/chat").get_json()["messages"]
    assert [m["role"] for m in messages] == ["user", "claude"]
    assert client.get("/api/chat?after=1").get_json()["messages"][0]["text"] == "done"


def test_api_errors(client):
    assert client.post("/api/chat", json={"text": ""}).status_code == 400
    assert client.post("/api/chat", data="x", content_type="text/plain").status_code == 400
    assert client.post("/api/chat/reply", json={}).status_code == 400


def test_cli_reply_and_unread(tmp_path, capsys):
    append_message(tmp_path, "user", "first")
    append_message(tmp_path, "claude", "answer")
    append_message(tmp_path, "user", "second")
    main(["--state-dir", str(tmp_path), "unread"])
    out = capsys.readouterr().out
    assert "second" in out and "first" not in out
    main(["--state-dir", str(tmp_path), "reply", "on it"])
    assert "on it" in capsys.readouterr().out and read_messages(tmp_path)[-1]["text"] == "on it"
    main(["--state-dir", str(tmp_path), "unread"])
    assert capsys.readouterr().out == ""


def test_watch_prints_only_new_user_messages(tmp_path):
    append_message(tmp_path, "user", "old")
    out = io.StringIO()
    calls = {"n": 0}

    def stop():
        calls["n"] += 1
        if calls["n"] == 1:
            append_message(tmp_path, "user", "new one")
            append_message(tmp_path, "claude", "my own reply")
        return calls["n"] > 2

    chat._watch(tmp_path, from_start=False, as_json=True, poll=0, stop=stop, out=out)
    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [m["text"] for m in lines] == ["new one"]
