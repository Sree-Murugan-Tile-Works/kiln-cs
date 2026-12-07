"""Chat between the owner (in the browser) and Claude (in Claude Code), through a log file.

Every message is one JSON line in `state/chat.jsonl` with a running number `seq`. The browser posts
user messages through the API; Claude reads them with `python -m duct_studio.chat watch` and answers
with `python -m duct_studio.chat reply "text"`. User messages can carry the context of the moment:
the selected faces, the sketch being edited, the camera and a screenshot (saved under `state/screens/`).
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

CHAT_FILE = "chat.jsonl"
SCREEN_DIR = "screens"
MAX_TEXT = 20_000
MAX_SCREENSHOT_BYTES = 8_000_000
ROLES = ("user", "claude")
PNG_PREFIX = "data:image/png;base64,"

_lock = threading.Lock()


class ChatError(ValueError):
    """A chat message that cannot be accepted; the message says why."""


def _path(state_dir: Path | str) -> Path:
    return Path(state_dir) / CHAT_FILE


def read_messages(state_dir: Path | str, after: int = 0) -> list[dict]:
    """All messages with seq greater than `after`, oldest first. Damaged lines are skipped."""
    path = _path(state_dir)
    if not path.exists():
        return []
    messages = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if message.get("seq", 0) > after:
            messages.append(message)
    return messages


def _save_screenshot(state_dir: Path | str, data_url: str, seq: int) -> str:
    if not isinstance(data_url, str) or not data_url.startswith(PNG_PREFIX):
        raise ChatError("screenshot: expected a PNG data URL")
    try:
        raw = base64.b64decode(data_url[len(PNG_PREFIX):], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ChatError("screenshot: not valid base64") from exc
    if len(raw) > MAX_SCREENSHOT_BYTES:
        raise ChatError(f"screenshot: larger than {MAX_SCREENSHOT_BYTES} bytes")
    if not raw.startswith(b"\x89PNG"):
        raise ChatError("screenshot: not a PNG image")
    folder = Path(state_dir) / SCREEN_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"msg{seq}.png"
    path.write_bytes(raw)
    return str(path)


def append_message(state_dir: Path | str, role: str, text: str, context: dict | None = None,
                   screenshot: str | None = None) -> dict:
    """Add a message and return it (with `seq`, `ts`, and `context.screenshot` as a file path)."""
    if role not in ROLES:
        raise ChatError(f"role: must be one of {ROLES}, got {role!r}")
    if not isinstance(text, str) or not text.strip():
        raise ChatError("text: a message cannot be empty")
    if len(text) > MAX_TEXT:
        raise ChatError(f"text: longer than {MAX_TEXT} characters")
    if context is not None and not isinstance(context, dict):
        raise ChatError("context: expected a mapping")
    path = _path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        seq = max((m.get("seq", 0) for m in read_messages(state_dir)), default=0) + 1
        context = dict(context or {})
        if screenshot:
            context["screenshot"] = _save_screenshot(state_dir, screenshot, seq)
        message = {"seq": seq, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "role": role, "text": text.strip(), "context": context}
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(message, ensure_ascii=False) + "\n")
    return message


def describe(message: dict) -> str:
    """One readable block for a message, for Claude's terminal."""
    lines = [f"[#{message['seq']}] {message['role']}: {message['text']}"]
    context = message.get("context") or {}
    selection = context.get("selection") or []
    faces = [s for s in selection if "/edge:" not in s]
    edges = [s for s in selection if "/edge:" in s]
    if faces:
        lines.append(f"  selected faces: {', '.join(faces)}")
    if edges:
        lines.append(f"  selected edges: {', '.join(edges)}")
    sketch = context.get("sketch")
    if sketch:
        lines.append(f"  sketch '{sketch.get('name')}' on {sketch.get('face')}: "
                     f"{json.dumps(sketch.get('shapes', []), separators=(',', ':'))}"
                     + (f" note: {sketch['note']}" if sketch.get("note") else ""))
    if context.get("view"):
        lines.append(f"  view: {json.dumps(context['view'], separators=(',', ':'))}")
    if context.get("screenshot"):
        lines.append(f"  screenshot: {context['screenshot']}")
    return "\n".join(lines)


def _watch(state_dir: Path, from_start: bool, as_json: bool, poll: float, stop=lambda: False, out=sys.stdout):
    last = 0 if from_start else max((m["seq"] for m in read_messages(state_dir)), default=0)
    while not stop():
        for message in read_messages(state_dir, last):
            last = message["seq"]
            if message["role"] == "user":
                print(json.dumps(message, ensure_ascii=False) if as_json else describe(message), file=out, flush=True)
        time.sleep(poll)


def main(argv=None) -> int:
    from .server import DEFAULT_STATE_DIR
    parser = argparse.ArgumentParser(prog="python -m duct_studio.chat", description=__doc__.split("\n")[0])
    parser.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR))
    sub = parser.add_subparsers(dest="command", required=True)
    watch = sub.add_parser("watch", help="print new user messages as they arrive")
    watch.add_argument("--from-start", action="store_true", help="also print messages already in the log")
    watch.add_argument("--json", action="store_true")
    watch.add_argument("--poll", type=float, default=0.5)
    reply = sub.add_parser("reply", help="send a reply that appears in the chat panel")
    reply.add_argument("text")
    unread = sub.add_parser("unread", help="print user messages that have no reply after them")
    args = parser.parse_args(argv)
    state_dir = Path(args.state_dir)
    if args.command == "reply":
        print(describe(append_message(state_dir, "claude", args.text)))
    elif args.command == "unread":
        messages = read_messages(state_dir)
        last_reply = max((m["seq"] for m in messages if m["role"] == "claude"), default=0)
        for m in messages:
            if m["role"] == "user" and m["seq"] > last_reply:
                print(describe(m))
    else:
        try:
            _watch(state_dir, args.from_start, args.json, args.poll)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
