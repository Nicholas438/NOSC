from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

MedicationStatus = Literal["active", "stopped", "prescribed", "uncertain"]


class Medication(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    dose: str | None
    status: MedicationStatus

    @field_validator("name")
    @classmethod
    def name_must_be_present(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("medication name must be a non-empty string")
        return cleaned

    @field_validator("dose")
    @classmethod
    def empty_dose_is_unknown(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        return cleaned


class ClinicalExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symptoms: list[str]
    medications: list[Medication]
    allergies_or_warnings: list[str]
    follow_up_actions: list[str]
    uncertainty_flags: list[str]

    @field_validator(
        "symptoms",
        "allergies_or_warnings",
        "follow_up_actions",
        "uncertainty_flags",
    )
    @classmethod
    def strip_strings(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            text = item.strip()
            if text:
                cleaned.append(text)
        return cleaned


class NoteExtraction(ClinicalExtraction):
    id: str


class NoteMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    latency_ms: float
    prompt_tokens: int | None
    completion_tokens: int | None
    estimated_cost_usd: float | None
    attempts: int
    used_fallback: bool


class MetricsRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: str
    notes: list[NoteMetrics]


GROQ_JSON_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "symptoms": {"type": "array", "items": {"type": "string"}},
        "medications": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "dose": {"type": ["string", "null"]},
                    "status": {
                        "type": "string",
                        "enum": ["active", "stopped", "prescribed", "uncertain"],
                    },
                },
                "required": ["name", "dose", "status"],
                "additionalProperties": False,
            },
        },
        "allergies_or_warnings": {"type": "array", "items": {"type": "string"}},
        "follow_up_actions": {"type": "array", "items": {"type": "string"}},
        "uncertainty_flags": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "symptoms",
        "medications",
        "allergies_or_warnings",
        "follow_up_actions",
        "uncertainty_flags",
    ],
    "additionalProperties": False,
}


def fallback_extraction(reason: str) -> ClinicalExtraction:
    return ClinicalExtraction(
        symptoms=[],
        medications=[],
        allergies_or_warnings=[],
        follow_up_actions=[],
        uncertainty_flags=[reason],
    )
