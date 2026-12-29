# Clinical Note Extractor — Architecture

Review this document before implementation. Feature code starts only after these decisions are accepted or revised.

## 1. Problem and constraints

[reqs.txt](reqs.txt) asks for a small Python extractor over 5 synthetic German clinical notes in [data/clinical_notes.json](data/clinical_notes.json). Each note must become a strict JSON object:

- `symptoms`: `string[]`
- `medications`: `Array<{ name: string, dose: string | null, status: "active" | "stopped" | "prescribed" | "uncertain" }>`
- `allergies_or_warnings`: `string[]`
- `follow_up_actions`: `string[]`
- `uncertainty_flags`: `string[]` (anything missing, ambiguous, or requiring doctor verification)

Hard requirements:

- Enforce a strict schema (Pydantic) with validation and retry/fallback.
- Never hallucinate doses, dates, or diagnoses. Incomplete notes (`note_03`, `note_04`, `note_05`) must surface gaps in `uncertainty_flags` with `null` / `"uncertain"` values.
- Provide a lightweight evaluation script with at least 5 automated checks covering schema validity, no fabricated values, and medication status accuracy.
- Log latency and estimated token cost per note.
- Keep everything runnable locally, with a README that has a 2-command setup.

Timebox guidance in the brief is 60–90 minutes of judgment over polish. This architecture stays inside that bound: a local CLI, one LLM provider, deterministic post-checks, and a small eval harness.

### Current repo state

- [data/clinical_notes.json](data/clinical_notes.json) holds the 5 German source notes. Extraction reads this file only.
- [data/translated.json](data/translated.json) holds English translations and is labeled validation-only. Extraction will not read this file as input, and will not use it to fill missing German content.
- [.env.example](.env.example) already expects `GROQ_API_KEY`.
- [README.md](README.md) is empty and will be written during implementation, including the required 5-to-6-line Decision Log.

## 2. Locked decisions

These were chosen during architecture review:

| Decision | Choice | Why |
| --- | --- | --- |
| Runtime | Groq only | `.env.example` already names `GROQ_API_KEY`. Extract and eval require a live key. No mock or offline model path. |
| Interface | CLI script | Two commands: extract, then eval. Fits the timebox and the “script or service” allowance in the brief. |
| Source language | German in, German out | Keep extracted string values in German, grounded in the source note. Avoids a second translation step that could invent or distort clinical facts. |
| Input file | `data/clinical_notes.json` | Restore the German notes before building. This file is the only extraction input. |

## 3. System shape

One local Python package. No web server, no database, no UI.

```mermaid
flowchart LR
  notes[clinical_notes.json] --> extract[extract CLI]
  extract --> groq[Groq chat completions]
  groq --> validate[Pydantic validate]
  validate -->|invalid| retry[retry with error feedback]
  retry --> groq
  validate -->|still invalid| fallback[safe fallback record]
  validate -->|valid| ground[source grounding checks]
  fallback --> out[output/extractions.json]
  ground --> out
  out --> eval[eval CLI]
  notes --> eval
  eval --> report[eval report plus latency and cost]
```

### Proposed module layout (implementation, not this step)

- `nosc/cli/` — `python -m nosc extract` and `python -m nosc eval`
- `nosc/services/` — Groq client, extraction pipeline, source grounding
- `nosc/eval/` — automated checks
- `nosc/schemas/` — Pydantic models matching the required JSON
- `nosc/core/` — paths and Groq price table
- `output/` — extractions and metrics (gitignored except maybe a sample)

README setup stays at two commands, for example:

```text
pip install -r requirements.txt
python -m nosc extract && python -m nosc eval
```

## 4. Strict schema

One Pydantic v2 model per note, plus a wrapper that includes `note_id`:

```text
symptoms: list[str]
medications: list[{
  name: str,
  dose: str | null,
  status: "active" | "stopped" | "prescribed" | "uncertain"
}]
allergies_or_warnings: list[str]
follow_up_actions: list[str]
uncertainty_flags: list[str]
```

Rules:

- Reject extra fields.
- Coerce nothing that would invent clinical content.
- Invalid `status` fails validation and triggers retry.
- `dose` may be `null`. It may not be an empty string standing in for unknown.

`output/extractions.json` contains only the note outputs: `id` plus the five clinical fields. Latency, token counts, and estimated cost are logged separately in `output/metrics.json`.

## 5. Anti-hallucination: prompt plus grounding

Prompt instructions alone are not enough. The model is told to copy only what the note supports, use `null` dose and `"uncertain"` status when incomplete, and put gaps in `uncertainty_flags`. After a schema-valid parse, deterministic grounding runs against the **German source text**.

Grounding rules:

- Every non-null `dose` must appear in the note (normalized for spacing and units). Otherwise set `dose` to `null`, set `status` to `"uncertain"` if needed, and add an `uncertainty_flags` entry.
- Medication `name` must be recoverable from the note, including truncated forms such as `Metf...` in `note_05`. Do not expand a truncated name into a full drug name unless the note itself contains that expansion.
- Do not emit dates or diagnoses that are not in the note. Follow-up timing such as “next Tuesday” may be copied as written. Calendar dates must not be invented.
- Uncertainty is derived from the source text: missing letter, unconfirmed finding, illegible or incomplete note, questioned dose, truncated medication name, or therapy that was only discussed. Matching notes must produce non-empty `uncertainty_flags`.

[data/translated.json](data/translated.json) is a human aid and optional eval reference. It is not used to fill missing German content.

## 6. Retry and fallback

1. Attempt 1: Groq JSON-mode (or equivalent structured output) with the extraction prompt.
2. On parse or schema failure: retry up to 2 times, feeding the validation error back to the model.
3. After retries fail: emit a **safe fallback** for that note: empty clinical arrays, and `uncertainty_flags` explaining extraction or validation failure. Fallback never fills doses, medications, or diagnoses.
4. Grounding corrections are not retries. They are deterministic post-processing on a schema-valid result.

A failed note still produces a record so eval can score the batch. The run as a whole fails if required checks fail.

## 7. Evaluation

Eval reads extractions plus the German source notes and fails the run if any required check fails.

| # | Check | What it proves |
| --- | --- | --- |
| 1 | Schema validity | Every note parses with the Pydantic model. |
| 2 | No fabricated doses | Every non-null dose is present in the source note. |
| 3 | No fabricated dates/diagnoses | Extracted date-like or diagnosis-like strings are grounded, or flagged uncertain. |
| 4 | Medication status accuracy | Golden expectations for the 5 notes, written from the restored German text. Examples from the English translations: ramipril `active`, amlodipine `stopped`, fosfomycin `prescribed`, incomplete metformin `uncertain`. |
| 5 | Uncertainty surfacing | Notes whose source text is incomplete or ambiguous have non-empty `uncertainty_flags`; incomplete medication fields use `null` / `"uncertain"`. |

Also log **latency** and **estimated token cost** per note from Groq usage (`prompt_tokens`, `completion_tokens`) times a documented Groq price table in code. If usage is missing, record tokens as unknown rather than inventing a cost.

Golden status fixtures are written only after the German notes are restored, so expected names and statuses match the actual source strings.

## 8. Groq model and secrets

- Default model: `openai/gpt-oss-120b` with strict JSON schema and `reasoning_effort=low`. Override with `GROQ_MODEL`. Chosen as the best cost-time-accuracy tradeoff among current Groq production models: strict schema support, stronger health/multilingual scores than `openai/gpt-oss-20b`, and negligible extra cost on 5 short notes.
- Load `GROQ_API_KEY` from the environment / `.env`. Fail fast if missing.
- Do not commit `.env`. Keep `.env.example` as the template.
- Extract and eval both require the key, because eval is run against live extractions.

## 9. Explicit non-goals for the first build

- HTTP API, UI, auth, persistence
- Mock LLM / local model
- Translating notes as part of extraction
- Using `translated.json` as a substitute for missing German notes
- Perfect clinical NLP. The bar is strict schema, grounding, uncertainty, and eval.

## 10. Open implementation notes

These do not change the architecture, but they block or shape the first build:

1. German notes are restored in [data/clinical_notes.json](data/clinical_notes.json).
2. Default Groq model is `openai/gpt-oss-120b`, recorded in README and `.env.example`.
3. Golden medication-status fixtures live in [data/golden_status.json](data/golden_status.json).
4. Groq price table is in `nosc/core/pricing.py`, rates as of 2026-12-30.

## 11. Review checklist

Accept or change each item before coding:

- [ ] Groq-only runtime, fail fast without `GROQ_API_KEY`
- [ ] CLI with `extract` then `eval`, no HTTP service
- [ ] German source notes in, German extracted values out
- [ ] `data/clinical_notes.json` restored and used as the only extraction input
- [ ] Pydantic v2 schema with the five required fields and closed medication `status` enum
- [ ] Deterministic grounding after schema validation
- [ ] Up to 2 retries, then safe empty fallback with uncertainty flags
- [ ] Five eval checks plus per-note latency and estimated token cost
- [ ] Non-goals in section 9 stay out of the first build

Implementation starts only after this checklist is signed off.
