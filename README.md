# Nosc clinical note extractor

Extracts a strict JSON record from the 5 synthetic German notes in `data/clinical_notes.json`.

## Setup

1. Copy `.env.example` to `.env` and set `GROQ_API_KEY`.
2. Install and run:

```text
pip install -r requirements.txt
python -m nosc extract
```

Evaluation suite
```text
python -m nosc eval
```text

Default model: `openai/gpt-oss-120b` (override with `GROQ_MODEL`).

Outputs:

- `output/extractions.json` — per-note clinical extraction only
- `output/metrics.json` — latency and estimated token cost per note
- `output/eval_report.json` — pass/fail for the 5 automated checks

## Decision Log

Drafted the architecture document and decisions before building to ensure that less corrections are needed.
Built the schema, grounding, and eval harness first so the model could not invent doses or statuses.
Kept extracted values in German and grounded every dose/name against the source note.
Biggest tradeoff: Groq `openai/gpt-oss-120b` with strict JSON schema and low reasoning effort, favoring accuracy over the cheaper 20B model.
AI tools sped up the pipeline and prompt draft; however they need to be corrected based on the output/structure when starting a project
With another day: Create a UI to run these CLI commands and a more comprehensive test suite.