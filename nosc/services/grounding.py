from __future__ import annotations

import re

from nosc.schemas.clinical import ClinicalExtraction, Medication

DATE_PATTERNS = [
    re.compile(r"\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\b"),
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b(?:19|20)\d{2}\b"),
]
TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:\.[A-Za-z0-9]+)?")
TRUNCATED_NAME_RE = re.compile(r"[A-Za-z]{3,}\.\.\.")
UNCERTAINTY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"unleserlich", re.IGNORECASE), "Notiz ist unleserlich und muss verifiziert werden."),
    (
        re.compile(r"unvollstaendig|unvollständig", re.IGNORECASE),
        "Notiz ist unvollstaendig und muss verifiziert werden.",
    ),
    (
        re.compile(r"nicht gesichert", re.IGNORECASE),
        "Angabe ist nicht gesichert und muss verifiziert werden.",
    ),
    (re.compile(r"\bV\.a\.", re.IGNORECASE), "Verdachtsangabe muss aerztlich verifiziert werden."),
    (
        re.compile(r"liegt noch nicht vor", re.IGNORECASE),
        "Erforderlicher Befund oder Brief liegt noch nicht vor.",
    ),
    (
        re.compile(r"nicht bekannt", re.IGNORECASE),
        "Angabe ist nicht bekannt und muss verifiziert werden.",
    ),
    (
        re.compile(r"verifiziert werden", re.IGNORECASE),
        "Angaben muessen mit der Praxis verifiziert werden.",
    ),
    (re.compile(r"\d+\s*\?"), "Dosis oder Angabe ist mit Fragezeichen versehen."),
    (TRUNCATED_NAME_RE, "Medikamentenname ist unvollstaendig."),
    (
        re.compile(r"besprochen", re.IGNORECASE),
        "Therapieaenderung wurde nur besprochen und ist nicht als Verordnung dokumentiert.",
    ),
]


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def compact(text: str) -> str:
    return re.sub(r"\s+", "", text).lower().replace(",", ".")


def source_contains_dose(source: str, dose: str) -> bool:
    compact_source = compact(source)
    compact_dose = compact(dose)
    if compact_dose and compact_dose in compact_source:
        return True
    numeric = re.sub(r"[^0-9.]", "", compact_dose)
    unit = re.sub(r"[0-9.]", "", compact_dose)
    if numeric and unit:
        return f"{numeric}{unit}" in compact_source
    return False


def dose_is_questioned(source: str, dose: str) -> bool:
    numeric = re.sub(r"[^0-9.]", "", compact(dose))
    if not numeric:
        return False
    return re.search(rf"{re.escape(numeric)}\s*\?", source) is not None


def name_recoverable(source: str, name: str) -> bool:
    compact_source = compact(source)
    compact_name = compact(name).rstrip(".")
    if compact_name and compact_name in compact_source:
        return True
    # Truncated source names such as "Metf..." must match a truncated extraction.
    truncated = TRUNCATED_NAME_RE.findall(source)
    for fragment in truncated:
        stem = compact(fragment).rstrip(".")
        if stem and (compact_name.startswith(stem) or stem.startswith(compact_name)):
            return compact_name.startswith(stem) and len(compact_name) <= len(stem) + 1
    return False


def token_supported(token: str, source_norm: str, source_tokens: list[str]) -> bool:
    if token in source_norm:
        return True
    for source_token in source_tokens:
        if token == source_token:
            return True
        if len(token) >= 5 and len(source_token) >= 5:
            if token.startswith(source_token) or source_token.startswith(token):
                return True
            if token[:5] == source_token[:5]:
                return True
    return False


def phrase_grounded(source: str, phrase: str) -> bool:
    source_norm = normalize(source)
    phrase_norm = normalize(phrase)
    if phrase_norm and phrase_norm in source_norm:
        return True
    tokens = [token.lower() for token in TOKEN_RE.findall(phrase) if len(token) > 2]
    source_tokens = [token.lower() for token in TOKEN_RE.findall(source)]
    if not tokens:
        return compact(phrase) in compact(source)
    hits = sum(1 for token in tokens if token_supported(token, source_norm, source_tokens))
    return hits / len(tokens) >= 0.6


def dates_in(text: str) -> list[str]:
    found: list[str] = []
    for pattern in DATE_PATTERNS:
        found.extend(pattern.findall(text))
    return found


def dates_grounded(source: str, text: str) -> bool:
    source_compact = compact(source)
    for date in dates_in(text):
        if compact(date) not in source_compact:
            return False
    return True


def add_flag(flags: list[str], message: str) -> None:
    if message not in flags:
        flags.append(message)


def detect_uncertainty_reasons(source_text: str) -> list[str]:
    reasons: list[str] = []
    for pattern, message in UNCERTAINTY_PATTERNS:
        if pattern.search(source_text):
            add_flag(reasons, message)
    return reasons


def name_is_truncated(source: str, name: str) -> bool:
    if "..." in name:
        return True
    compact_name = compact(name).rstrip(".")
    for fragment in TRUNCATED_NAME_RE.findall(source):
        stem = compact(fragment).rstrip(".")
        if stem and compact_name.startswith(stem):
            return True
    return False


def ground_extraction(
    extraction: ClinicalExtraction,
    source_text: str,
) -> ClinicalExtraction:
    flags = list(extraction.uncertainty_flags)
    grounded_meds: list[Medication] = []

    for med in extraction.medications:
        name = med.name
        dose = med.dose
        status = med.status

        if not name_recoverable(source_text, name):
            add_flag(
                flags,
                f"Medikamentenname '{name}' ist in der Notiz nicht belegt und wurde verworfen.",
            )
            continue

        if dose is not None and (
            not source_contains_dose(source_text, dose) or dose_is_questioned(source_text, dose)
        ):
            add_flag(
                flags,
                f"Dosis fuer '{name}' ist unbelegt oder unsicher und wurde auf null gesetzt.",
            )
            dose = None
            status = "uncertain"

        if name_is_truncated(source_text, name):
            add_flag(
                flags,
                f"Medikamentenname '{name}' ist unvollstaendig und muss verifiziert werden.",
            )
            dose = None
            status = "uncertain"

        grounded_meds.append(Medication(name=name, dose=dose, status=status))

    def keep_grounded(values: list[str], field_name: str) -> list[str]:
        kept: list[str] = []
        for value in values:
            if phrase_grounded(source_text, value) and dates_grounded(source_text, value):
                kept.append(value)
            else:
                add_flag(
                    flags,
                    f"Unbelegter Wert in {field_name} wurde entfernt: '{value}'.",
                )
        return kept

    symptoms = keep_grounded(extraction.symptoms, "symptoms")
    allergies = keep_grounded(extraction.allergies_or_warnings, "allergies_or_warnings")
    follow_ups = keep_grounded(extraction.follow_up_actions, "follow_up_actions")

    for reason in detect_uncertainty_reasons(source_text):
        add_flag(flags, reason)

    return ClinicalExtraction(
        symptoms=symptoms,
        medications=grounded_meds,
        allergies_or_warnings=allergies,
        follow_up_actions=follow_ups,
        uncertainty_flags=flags,
    )
