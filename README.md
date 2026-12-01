# Ghosh Polymers — dispatch gate

Discovery output plus the tool that produces it. `run.sh` reads the gate register
and the interview transcript and writes `output/result.json` in the schema the
brief supplied.

## Run

```bash
./run.sh          # -> output/result.json
```

Python 3.10+. Only `jsonschema` is required (installed on demand).

## What is where

| Path | Role |
|---|---|
| `config/gate_pass.json` | domain pack: column aliases, night window, e-way bill threshold, cue phrases, plan steps |
| `data/register.json` | October gate register, handed over by Bablu |
| `interviews.json` | 32 answers from Dev, Anjali and Bablu |
| `schema.json` | `output_schema` returned by `get_brief` |
| `solve.py` | normalise -> compute findings -> extract requirements -> validate -> write |
| `fetch_data.py` | MCP fixture fetcher (`python fetch_data.py register`) |
| `interview.py` | MCP interview harness (`python interview.py` with `questions.json`) |

## Design

Findings are **computed**, never typed: counts, night window, duplicate invoice
numbers, party concentration and the vehicle anomaly all come from the register at
run time. Requirements are traced to the sentence that produced them and carry the
speaker's id.

Nothing about this site is in the code. A new factory is a new `config/gate_pass.json`
and a new register; the aliases absorb different column names.

## The model call

`solve.py:llm_polish()` is the one step where a language model is the right tool:
turning terse analyst notes into readable plan and open-question prose. It speaks
any OpenAI-compatible endpoint via `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`, or
the OpenCode CLI via `LLM_CLI=opencode`.

The shipped `output/result.json` is the deterministic run of `./run.sh`, so it
reproduces exactly. The model path was exercised separately on this machine with
`LLM_CLI=opencode` (`deepseek-v4.1-flash-free`); it rewrote all 14 plan and
open-question lines, and every line was checked against the original: if a single
digit token changes, that line is rejected and the deterministic draft is kept.
Without a model, `run.sh` still produces the same facts and the same schema.

## Known breaks

- If the register is a PDF or a photo, `normalise_rows()` does not OCR it; the
  pipeline starts from the JSON export `get_data` serves.
- Thresholds are config, but the e-way bill rule is only checked when invoice
  values are present. Anjali did not release them, so the rule is enforced at
  capture time, not retro-audited.
- Contradiction detection pairs universal claims against exception language. It
  catches Dev's "always" against Bablu's night account; a subtler disagreement
  between two people using the same words would slip through.
