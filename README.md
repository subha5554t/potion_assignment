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
| `interviews.json` | 55 logged answers from Dev, Anjali and Bablu |
| `schema.json` | `output_schema` returned by `get_brief` |
| `solve.py` | normalise -> compute findings -> extract requirements -> validate -> write |
| `writeup.txt` | the half-page write-up submitted alongside the zip |
| `requirements.txt` | runtime deps: `jsonschema` for the tool, `mcp` for the interview and submit scripts |
| `fetch_data.py` | MCP fixture fetcher (`python fetch_data.py register`) |
| `interview.py` | MCP interview harness (`python interview.py` with `questions.json`) |

## Discovery

All 60 questions used; 55 answers are in the transcript, because five calls dropped
before the reply arrived. The first 45 built the picture. After that the answers were
verbatim repeats — Bablu re-told the night process, Anjali re-read the e-way bill rule
— with one real find: **Montu**, the part-time relief guard who writes the night chits
when Bablu is off and has them checked the next morning.

- **Dev (owner)** — what the gate must guarantee. Short answers, no interest in
  process or money; repeated "every truck has an invoice before it leaves" even
  when the register says otherwise.
- **Anjali (accounts)** — money. Sanctioned budget of ₹1,20,000 all-in including
  hardware, the e-way bill rule above ₹50,000, and the checkpost penalty behind it.
  She would not release the sales list without Dev's word.
- **Bablu (guard)** — the actual process. The red register, the night chits, no
  internet in the cabin, signal dead at the weighbridge, the office 200 m away.

The register was handed over by Bablu under the key `register`.

## Design

Findings are **computed**, never typed: counts, night window, duplicate invoice
numbers, party concentration and the vehicle anomaly all come from the register at
run time. Requirements are traced to the sentence that produced them and carry the
speaker's id.

Nothing about this site is in the code. A new factory is a new `config/gate_pass.json`
and a new register; the aliases absorb different column names.

## The model call

The model is used for prose, never for numbers. `solve.py:llm_polish()` rewrites the
plan and open-question lines; every returned line is compared against the draft and
rejected if a single digit token moves. Backends: any OpenAI-compatible endpoint
(`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`) or a local CLI (`LLM_CLI=opencode`).

The shipped `output/result.json` is the deterministic `./run.sh` run, so it reproduces
exactly. The model path was exercised separately on this machine: it rewrote all 14
lines and all 14 were accepted. No API key was configured here, so the shipped file
does not depend on one.

## Known breaks

- If the register is a PDF or a photo, `normalise_rows()` does not OCR it; the
  pipeline starts from the JSON export `get_data` serves.
- Thresholds are config, but the e-way bill rule is only checked when invoice
  values are present. Anjali did not release them, so the rule is enforced at
  capture time, not retro-audited.
- Contradiction detection pairs universal claims against exception language. It
  catches Dev's "always" against Bablu's night account; a subtler disagreement
  between two people using the same words would slip through.
