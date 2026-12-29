from __future__ import annotations

import json
import time
from typing import Any

from pydantic import ValidationError

from nosc.core.paths import EXTRACTIONS_PATH, METRICS_PATH, OUTPUT_DIR
from nosc.core.pricing import estimate_cost_usd
from nosc.schemas.clinical import (
    ClinicalExtraction,
    MetricsRun,
    NoteExtraction,
    NoteMetrics,
    fallback_extraction,
)
from nosc.schemas.notes import ClinicalNote
from nosc.services.grounding import ground_extraction
from nosc.services.llm import build_client, extract_note, load_settings, parse_json_content
from nosc.services.notes import load_notes

MAX_ATTEMPTS = 3  # first try + 2 retries


def _validate_payload(payload: dict[str, Any]) -> ClinicalExtraction:
    return ClinicalExtraction.model_validate(payload)


def _empty_note_result(note_id: str, reason: str) -> tuple[NoteExtraction, NoteMetrics]:
    extraction = fallback_extraction(reason)
    metrics = NoteMetrics(
        id=note_id,
        latency_ms=0.0,
        prompt_tokens=None,
        completion_tokens=None,
        estimated_cost_usd=None,
        attempts=0,
        used_fallback=True,
    )
    return NoteExtraction(id=note_id, **extraction.model_dump()), metrics


def extract_one(client, model: str, note: ClinicalNote) -> tuple[NoteExtraction, NoteMetrics]:
    note_id = note.id
    note_text = note.text
    if not note_text.strip():
        return _empty_note_result(
            note_id,
            "Notiztext fehlt oder ist leer und muss aerztlich verifiziert werden.",
        )

    started = time.perf_counter()
    prompt_tokens = 0
    completion_tokens = 0
    saw_usage = False
    last_error = "unknown extraction error"
    extraction: ClinicalExtraction | None = None
    attempts = 0

    for attempt in range(1, MAX_ATTEMPTS + 1):
        attempts = attempt
        repair = None if attempt == 1 else last_error
        try:
            llm_response = extract_note(
                client,
                model,
                note_id,
                note_text,
                repair_error=repair,
            )
        except Exception as exc:  # network / API errors still get retry + fallback
            last_error = f"Groq request failed: {exc}"
            continue

        if llm_response.prompt_tokens is not None:
            prompt_tokens += llm_response.prompt_tokens
            saw_usage = True
        if llm_response.completion_tokens is not None:
            completion_tokens += llm_response.completion_tokens
            saw_usage = True

        try:
            payload = parse_json_content(llm_response.content)
            extraction = _validate_payload(payload)
            break
        except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
            last_error = str(exc)
            extraction = None

    used_fallback = extraction is None
    if extraction is None:
        extraction = fallback_extraction(
            f"Extraktion fehlgeschlagen nach {attempts} Versuchen: {last_error}"
        )
    else:
        extraction = ground_extraction(extraction, note_text)
        if note.language and note.language.lower() != "de":
            flags = list(extraction.uncertainty_flags)
            flags.append(
                f"Sprache '{note.language}' ist nicht Deutsch; Extraktion muss verifiziert werden."
            )
            extraction = extraction.model_copy(update={"uncertainty_flags": flags})

    latency_ms = round((time.perf_counter() - started) * 1000, 2)
    metrics = NoteMetrics(
        id=note_id,
        latency_ms=latency_ms,
        prompt_tokens=prompt_tokens if saw_usage else None,
        completion_tokens=completion_tokens if saw_usage else None,
        estimated_cost_usd=estimate_cost_usd(
            model,
            prompt_tokens if saw_usage else None,
            completion_tokens if saw_usage else None,
        ),
        attempts=attempts,
        used_fallback=used_fallback,
    )
    note_output = NoteExtraction(id=note_id, **extraction.model_dump())
    return note_output, metrics


def run_extract() -> tuple[list[NoteExtraction], MetricsRun]:
    api_key, model = load_settings()
    client = build_client(api_key)
    notes = load_notes()
    pairs = [extract_one(client, model, note) for note in notes]
    extractions = [extraction for extraction, _metrics in pairs]
    metrics_run = MetricsRun(model=model, notes=[metrics for _extraction, metrics in pairs])

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    EXTRACTIONS_PATH.write_text(
        json.dumps([item.model_dump() for item in extractions], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    METRICS_PATH.write_text(
        metrics_run.model_dump_json(indent=2),
        encoding="utf-8",
    )
    return extractions, metrics_run
