from __future__ import annotations

import json
import os
from dataclasses import dataclass

from dotenv import load_dotenv
from groq import Groq

from nosc.core.paths import ROOT
from nosc.schemas.clinical import GROQ_JSON_SCHEMA

DEFAULT_MODEL = "openai/gpt-oss-120b"
DEFAULT_REASONING_EFFORT = "low"
MAX_COMPLETION_TOKENS = 2048

SYSTEM_PROMPT = """You extract structured facts from German clinical notes.

Rules:
- Copy only what the note supports. Keep extracted string values in German.
- Never invent doses, dates, diagnoses, medication names, or allergy details.
- If a dose is missing, questioned, or incomplete, set dose to null and status to "uncertain".
- If a medication name is truncated (for example "Metf..."), keep the truncated form. Do not expand it.
- Medication status must be one of: active, stopped, prescribed, uncertain.
  - active: currently taken
  - stopped: discontinued
  - prescribed: newly prescribed in this note
  - uncertain: discussed, incomplete, questioned, or unclear
- A discussed medication change is not a prescription.
- Put missing, ambiguous, or doctor-verification items in uncertainty_flags.
- If the note is incomplete, illegible, or awaiting a letter, uncertainty_flags must be non-empty.
- Prefer copying short spans from the note rather than paraphrasing.
- Return JSON only, matching the schema.
"""


@dataclass
class LlmResponse:
    content: str
    prompt_tokens: int | None
    completion_tokens: int | None


def load_settings() -> tuple[str, str]:
    load_dotenv(ROOT / ".env")
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "your_groq_api_key":
        raise SystemExit(
            "GROQ_API_KEY is missing. Copy .env.example to .env and set a real key."
        )
    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    return api_key, model


def build_client(api_key: str) -> Groq:
    return Groq(api_key=api_key)


def extract_note(
    client: Groq,
    model: str,
    note_id: str,
    note_text: str,
    repair_error: str | None = None,
) -> LlmResponse:
    user_parts = [
        f"note_id: {note_id}",
        "clinical_note:",
        note_text,
    ]
    if repair_error:
        user_parts.extend(
            [
                "",
                "The previous JSON failed validation. Fix it without inventing facts.",
                f"Validation error: {repair_error}",
            ]
        )

    response = client.chat.completions.create(
        model=model,
        temperature=0,
        max_completion_tokens=MAX_COMPLETION_TOKENS,
        reasoning_effort=DEFAULT_REASONING_EFFORT,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "\n".join(user_parts)},
        ],
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "clinical_extraction",
                "strict": True,
                "schema": GROQ_JSON_SCHEMA,
            },
        },
    )

    if not response.choices:
        raise ValueError("model returned no choices")
    message = response.choices[0].message
    content = message.content or ""
    usage = response.usage
    prompt_tokens = getattr(usage, "prompt_tokens", None) if usage else None
    completion_tokens = getattr(usage, "completion_tokens", None) if usage else None
    return LlmResponse(
        content=content,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


def parse_json_content(content: str) -> dict:
    if not content or not content.strip():
        raise ValueError("model returned empty content")
    payload = json.loads(content)
    if not isinstance(payload, dict):
        raise ValueError("model JSON must be an object")
    return payload
