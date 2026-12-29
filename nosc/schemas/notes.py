from pydantic import BaseModel, ConfigDict, field_validator


class ClinicalNote(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    text: str
    language: str | None = None

    @field_validator("id")
    @classmethod
    def id_must_be_present(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("note id must be a non-empty string")
        return cleaned

    @field_validator("text")
    @classmethod
    def text_must_be_string(cls, value: str) -> str:
        return value

    @field_validator("language")
    @classmethod
    def language_must_be_present_if_set(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("language must be a non-empty string when provided")
        return cleaned
