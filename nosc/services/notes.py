from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from nosc.core.errors import InputError
from nosc.core.paths import NOTES_PATH
from nosc.schemas.notes import ClinicalNote


def load_json_file(path: Path) -> object:
    if not path.exists():
        raise InputError(f"Missing file: {path}")
    if path.stat().st_size == 0:
        raise InputError(f"File is empty: {path}")
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError(f"File is not valid UTF-8: {path}") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"File is not valid JSON: {path} ({exc.msg})") from exc


def load_notes(path: Path = NOTES_PATH) -> list[ClinicalNote]:
    payload = load_json_file(path)
    if not isinstance(payload, list):
        raise InputError(f"{path.name} must be a JSON array of notes")
    if not payload:
        raise InputError(f"{path.name} must contain at least one note")

    notes: list[ClinicalNote] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise InputError(f"Note at index {index} must be a JSON object")
        try:
            note = ClinicalNote.model_validate(item)
        except ValidationError as exc:
            raise InputError(f"Note at index {index} is invalid: {exc}") from exc
        if note.id in seen_ids:
            raise InputError(f"Duplicate note id: {note.id}")
        seen_ids.add(note.id)
        notes.append(note)
    return notes
