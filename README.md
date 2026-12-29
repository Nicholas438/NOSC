# Nosc clinical note extractor

Extracts a strict JSON record from the 5 synthetic German notes in `data/clinical_notes.json`.

## Setup

1. Copy `.env.example` to `.env` and set `GROQ_API_KEY`.
2. Install and run:

```text
pip install -r requirements.txt
python -m nosc extract && python -m nosc eval
```

Default model: `openai/gpt-oss-120b` (override with `GROQ_MODEL`).

Outputs:

- `output/extractions.json` — per-note clinical extraction only
- `output/metrics.json` — latency and estimated token cost per note
- `output/eval_report.json` — pass/fail for the 5 automated checks

## Decision Log

Built the schema, grounding, and eval harness first so the model could not invent doses or statuses.
Biggest tradeoff: Groq `openai/gpt-oss-120b` with strict JSON schema and low reasoning effort, favoring accuracy over the cheaper 20B model.
AI tools sped up the pipeline and prompt draft; they were weaker on German status nuance such as “besprochen” vs prescribed.
Kept extracted values in German and grounded every dose/name against the source note.
With another day: add span offsets, a held-out note set, and a small review UI for uncertainty flags.
