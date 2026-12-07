"""Version history of the spec: a snapshot file for every change, with a plain-language summary.

Snapshots live in `state/history/<YYYYmmdd-HHMMSS>-<hash>.yaml`. They are taken whenever the spec file
content differs from the newest snapshot, so edits made by hand or by Claude can always be undone with
`restore`. Restoring first snapshots the current file, so nothing is ever lost.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path

import yaml

from .spec import SpecError, parse_spec

SNAPSHOT_NAME = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{10}\.yaml$")
MAX_SUMMARY_LINES = 12


def content_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def _load(text: str):
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError:
        return None


def diff_specs(old, new) -> list[str]:
    """Short sentences describing what changed between two loaded specs."""
    if not isinstance(old, dict) or not isinstance(new, dict):
        return ["spec could not be compared (not valid YAML)"]
    lines = []
    def parts_of(spec):   # a broken spec may hold anything under "parts"
        parts = spec.get("parts")
        return {p.get("id"): p for p in parts if isinstance(p, dict)} if isinstance(parts, list) else {}

    old_parts, new_parts = parts_of(old), parts_of(new)
    for pid in new_parts.keys() - old_parts.keys():
        lines.append(f"added part {pid} ({new_parts[pid].get('kind')}, {new_parts[pid].get('material')})")
    for pid in old_parts.keys() - new_parts.keys():
        lines.append(f"removed part {pid}")
    for pid in [p for p in new_parts if p in old_parts]:
        before, after = old_parts[pid], new_parts[pid]
        for key in sorted(before.keys() | after.keys()):
            if before.get(key) != after.get(key):
                lines.append(f"{pid}: {key} {before.get(key, '-')} -> {after.get(key, '-')}")
    for key in ("name", "materials", "centerline", "units", "floor_z", "openings"):
        if old.get(key) != new.get(key):
            lines.append(f"{key} changed")
    return lines[:MAX_SUMMARY_LINES] + (["..."] if len(lines) > MAX_SUMMARY_LINES else [])


def _names(history_dir: Path) -> list[str]:
    if not history_dir.exists():
        return []
    return sorted(p.name for p in history_dir.iterdir() if SNAPSHOT_NAME.match(p.name))


def snapshot_if_changed(spec_file: Path | str, history_dir: Path | str, now: datetime | None = None) -> dict | None:
    """Save the spec if it differs from the newest snapshot. Returns the new entry, or None if unchanged."""
    spec_file, history_dir = Path(spec_file), Path(history_dir)
    try:
        text = spec_file.read_text(encoding="utf-8")
    except OSError:
        return None
    digest = content_hash(text)
    names = _names(history_dir)
    if names and names[-1].endswith(f"-{digest}.yaml"):
        return None
    history_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    name = f"{stamp}-{digest}.yaml"
    (history_dir / name).write_text(text, encoding="utf-8")
    previous = _load((history_dir / names[-1]).read_text(encoding="utf-8")) if names else None
    summary = diff_specs(previous, _load(text)) if names else ["first snapshot"]
    return {"name": name, "ts": _pretty(name), "summary": summary}


def _pretty(name: str) -> str:
    return datetime.strptime(name[:15], "%Y%m%d-%H%M%S").strftime("%Y-%m-%d %H:%M:%S")


def list_snapshots(history_dir: Path | str, limit: int = 50) -> list[dict]:
    """Newest first, each with a summary of its change against the snapshot before it."""
    history_dir = Path(history_dir)
    names = _names(history_dir)
    entries = []
    previous = None
    for name in names:
        loaded = _load((history_dir / name).read_text(encoding="utf-8"))
        summary = diff_specs(previous, loaded) if previous is not None else ["first snapshot"]
        entries.append({"name": name, "ts": _pretty(name), "summary": summary})
        previous = loaded
    return entries[::-1][:limit]


def restore(spec_file: Path | str, history_dir: Path | str, name: str) -> None:
    """Put a snapshot back as the current spec. Raises SpecError for an unknown or invalid snapshot."""
    spec_file, history_dir = Path(spec_file), Path(history_dir)
    if not SNAPSHOT_NAME.match(str(name)):
        raise SpecError(f"unknown snapshot {name!r}")
    source = history_dir / name
    if not source.exists():
        raise SpecError(f"unknown snapshot {name!r}")
    text = source.read_text(encoding="utf-8")
    parse_spec(_load(text))                       # refuse to restore something the viewer cannot open
    snapshot_if_changed(spec_file, history_dir)   # keep the current version so the restore can be undone
    temp = spec_file.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(spec_file)
