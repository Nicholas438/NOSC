from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from nosc.core.errors import InputError
from nosc.core.paths import (
    EVAL_REPORT_PATH,
    EXTRACTIONS_PATH,
    GOLDEN_PATH,
    METRICS_PATH,
    OUTPUT_DIR,
)
from nosc.schemas.clinical import ClinicalExtraction, MetricsRun, NoteExtraction
from nosc.services.notes import load_json_file, load_notes
from nosc.services.grounding import (
    dates_grounded,
    detect_uncertainty_reasons,
    dose_is_questioned,
    name_is_truncated,
    name_recoverable,
    phrase_grounded,
    source_contains_dose,
)


def _notes_by_id() -> dict[str, str]:
    return {note.id: note.text for note in load_notes()}


def _find_med(extraction: ClinicalExtraction, name_contains: str):
    needle = name_contains.lower()
    for med in extraction.medications:
        if needle in med.name.lower():
            return med
    return None


def check_schema(notes: list[NoteExtraction]) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if len(notes) != 5:
        errors.append(f"expected 5 notes, found {len(notes)}")
    for note in notes:
        try:
            ClinicalExtraction.model_validate(note.model_dump(exclude={"id"}))
        except ValidationError as exc:
            errors.append(f"{note.id}: {exc}")
    return not errors, errors


def check_no_fabricated_doses(
    notes: list[NoteExtraction], sources: dict[str, str]
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    for note in notes:
        source = sources.get(note.id)
        if source is None:
            errors.append(f"{note.id}: no matching source note")
            continue
        for med in note.medications:
            if med.dose is None:
                continue
            if not source_contains_dose(source, med.dose) or dose_is_questioned(source, med.dose):
                errors.append(
                    f"{note.id}: dose '{med.dose}' for '{med.name}' is not grounded"
                )
            if not name_recoverable(source, med.name):
                errors.append(
                    f"{note.id}: medication name '{med.name}' is not grounded"
                )
    return not errors, errors


def check_no_fabricated_dates_or_diagnoses(
    notes: list[NoteExtraction], sources: dict[str, str]
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    for note in notes:
        source = sources.get(note.id)
        if source is None:
            errors.append(f"{note.id}: no matching source note")
            continue
        fields = {
            "symptoms": note.symptoms,
            "allergies_or_warnings": note.allergies_or_warnings,
            "follow_up_actions": note.follow_up_actions,
            "uncertainty_flags": note.uncertainty_flags,
        }
        for field_name, values in fields.items():
            for value in values:
                if not dates_grounded(source, value):
                    errors.append(
                        f"{note.id}: ungrounded date in {field_name}: '{value}'"
                    )
                if field_name != "uncertainty_flags" and not phrase_grounded(source, value):
                    errors.append(
                        f"{note.id}: ungrounded {field_name} value: '{value}'"
                    )
        for med in note.medications:
            if not name_recoverable(source, med.name):
                errors.append(
                    f"{note.id}: ungrounded medication name '{med.name}'"
                )
    return not errors, errors


def check_medication_status(
    notes: list[NoteExtraction], golden: dict[str, Any]
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    by_id = {note.id: note for note in notes}

    for note_id, expected in golden["required"].items():
        extraction = by_id.get(note_id)
        if extraction is None:
            errors.append(f"{note_id}: missing extraction")
            continue
        if expected.get("medications_empty") and extraction.medications:
            errors.append(f"{note_id}: expected no medications, found {len(extraction.medications)}")
        for item in expected.get("medications", []):
            med = _find_med(extraction, item["name_contains"])
            if med is None:
                errors.append(
                    f"{note_id}: missing medication containing '{item['name_contains']}'"
                )
                continue
            if med.status != item["status"]:
                errors.append(
                    f"{note_id}: '{med.name}' status is '{med.status}', expected '{item['status']}'"
                )
            if "dose" in item and med.dose != item["dose"]:
                errors.append(
                    f"{note_id}: '{med.name}' dose is {med.dose!r}, expected {item['dose']!r}"
                )

    for note_id, optional_meds in golden.get("optional", {}).items():
        extraction = by_id.get(note_id)
        if extraction is None:
            continue
        for item in optional_meds:
            med = _find_med(extraction, item["name_contains"])
            if med is None:
                continue
            allowed = item["allowed_status"]
            if med.status not in allowed:
                errors.append(
                    f"{note_id}: optional '{med.name}' status '{med.status}' not in {allowed}"
                )
    return not errors, errors


def check_uncertainty(
    notes: list[NoteExtraction], sources: dict[str, str]
) -> tuple[bool, list[str]]:
    errors: list[str] = []
    for note in notes:
        source = sources.get(note.id)
        if source is None:
            errors.append(f"{note.id}: no matching source note")
            continue
        reasons = detect_uncertainty_reasons(source)
        if reasons and not note.uncertainty_flags:
            errors.append(f"{note.id}: source is uncertain but uncertainty_flags is empty")
        for med in note.medications:
            truncated = name_is_truncated(source, med.name)
            questioned = med.dose is not None and dose_is_questioned(source, med.dose)
            if not truncated and not questioned:
                continue
            if med.dose is not None:
                errors.append(f"{note.id}: incomplete dose must be null, got {med.dose!r}")
            if med.status != "uncertain":
                errors.append(
                    f"{note.id}: incomplete medication status must be 'uncertain'"
                )
    return not errors, errors


def _load_extractions() -> list[NoteExtraction]:
    payload = load_json_file(EXTRACTIONS_PATH)
    if not isinstance(payload, list):
        raise InputError("extractions.json must be a JSON array of note outputs")
    notes: list[NoteExtraction] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(payload):
        try:
            note = NoteExtraction.model_validate(item)
        except ValidationError as exc:
            raise InputError(f"Extraction at index {index} is invalid: {exc}") from exc
        if note.id in seen_ids:
            raise InputError(f"Duplicate extraction id: {note.id}")
        seen_ids.add(note.id)
        notes.append(note)
    return notes


def run_eval() -> dict[str, Any]:
    sources = _notes_by_id()
    golden = load_json_file(GOLDEN_PATH)
    if not isinstance(golden, dict) or "required" not in golden:
        raise InputError("golden_status.json must be a JSON object with a 'required' map")
    notes = _load_extractions()
    try:
        metrics_run = MetricsRun.model_validate(load_json_file(METRICS_PATH))
    except ValidationError as exc:
        raise InputError(f"metrics.json is invalid: {exc}") from exc

    checks = [
        ("schema_validity", check_schema(notes)),
        ("no_fabricated_doses", check_no_fabricated_doses(notes, sources)),
        ("no_fabricated_dates_or_diagnoses", check_no_fabricated_dates_or_diagnoses(notes, sources)),
        ("medication_status_accuracy", check_medication_status(notes, golden)),
        ("uncertainty_surfacing", check_uncertainty(notes, sources)),
    ]

    report_checks = []
    all_passed = True
    for name, (passed, errors) in checks:
        all_passed = all_passed and passed
        report_checks.append({"name": name, "passed": passed, "errors": errors})

    report = {
        "passed": all_passed,
        "model": metrics_run.model,
        "checks": report_checks,
        "metrics": [item.model_dump() for item in metrics_run.notes],
    }
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    EVAL_REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
