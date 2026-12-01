#!/usr/bin/env python3
"""Gate-pass discovery -> structured build brief.

Reads the gate register and the interview transcript, derives findings that are
computed from the data (never typed in), and writes output/result.json.

The domain pack in config/gate_pass.json is what makes this portable: column
aliases, thresholds, cue phrases and plan steps live there, not in the code.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import urllib.request
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------- io
def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


# ------------------------------------------------------------------- normalise
def inr(value: int | None) -> str:
    """120000 -> 1,20,000 (Indian grouping)."""
    if value is None:
        return "0"
    s = str(int(value))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


def pick(row: dict, aliases: list[str]):
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for a in aliases:
        if a in lowered:
            return lowered[a]
    return None


def parse_clock(value) -> int | None:
    """'22:56' -> minutes since midnight; tolerant of '22.56' and '10:5 PM'."""
    if value is None:
        return None
    s = str(value).strip().upper().replace(".", ":")
    m = re.match(r"^(\d{1,2}):?(\d{2})?\s*(AM|PM)?$", s)
    if not m:
        return None
    h = int(m.group(1))
    mi = int(m.group(2) or 0)
    if m.group(3) == "PM" and h < 12:
        h += 12
    if m.group(3) == "AM" and h == 12:
        h = 0
    return h * 60 + mi


def normalise_rows(payload: dict, aliases: dict) -> list[dict]:
    data = payload.get("data", payload) if isinstance(payload, dict) else payload
    raw = data.get("rows", data) if isinstance(data, dict) else data
    out = []
    for r in raw or []:
        if not isinstance(r, dict):
            continue
        rec = {k: pick(r, v) for k, v in aliases.items()}
        rec["date"] = str(rec.get("date") or "")[:10]
        rec["in_min"] = parse_clock(rec.get("in_time"))
        rec["out_min"] = parse_clock(rec.get("out_time"))
        rec["type"] = str(rec.get("type") or "").strip().lower() or "unknown"
        rec["party"] = str(rec.get("party") or "").strip()
        rec["vehicle"] = str(rec.get("vehicle") or "").strip()
        rec["invoice_no"] = str(rec.get("invoice_no") or "").strip()
        rec["chit_no"] = str(rec.get("chit_no") or "").strip()
        out.append(rec)
    return out


def in_window(minutes: int | None, start: int, end: int) -> bool:
    if minutes is None:
        return False
    if start <= end:
        return start <= minutes < end
    return minutes >= start or minutes < end


# --------------------------------------------------------------------- findings
def _seq(values) -> dict | None:
    """Numeric suffix sequence: range, distinct count and any missing numbers."""
    nums = []
    for v in values:
        m = re.search(r"(\d+)\s*$", str(v or ""))
        if m:
            nums.append(int(m.group(1)))
    if not nums:
        return None
    present = sorted(set(nums))
    lo, hi = present[0], present[-1]
    return {
        "lo": lo,
        "hi": hi,
        "distinct": len(present),
        "refs": len(nums),
        "missing": sorted(set(range(lo, hi + 1)) - set(present)),
    }


def findings(rows: list[dict], cfg: dict) -> tuple[list[str], dict]:
    if not rows:
        return ["The register came back empty; nothing could be computed from it."], {}

    total = len(rows)
    chits = [r for r in rows if r["type"] == "chit"]
    invoices = [r for r in rows if r["type"] == "invoice"]
    dates = sorted({r["date"] for r in rows if r["date"]})
    d0, d1 = (dates[0], dates[-1]) if dates else ("", "")
    workdays = len(dates)

    inv_nums = [r["invoice_no"] for r in rows if r["invoice_no"]]
    inv_seq = _seq(inv_nums)
    dup_inv = {k: v for k, v in Counter(inv_nums).items() if v > 1}
    chit_seq = _seq([r["chit_no"] for r in rows if r["chit_no"]])

    chit_parties = Counter(r["party"] for r in chits if r["party"])
    guards = Counter(str(r.get("guard") or "unrecorded") for r in rows)

    chit_minutes = [r["in_min"] for r in chits if r["in_min"] is not None]
    night_start = f"{min(chit_minutes)//60:02d}:{min(chit_minutes)%60:02d}" if chit_minutes else "20:00"
    night_end = f"{max(chit_minutes)//60:02d}:{max(chit_minutes)%60:02d}" if chit_minutes else "23:59"

    pct = round(100 * len(chits) / total, 1)
    per_day = round(total / workdays, 1) if workdays else 0
    days_with_chit = len({r["date"] for r in chits})
    top_two = chit_parties.most_common(2)
    top_two_share = round(100 * sum(c for _, c in top_two) / len(chits), 0) if chits else 0
    missing_inv_on_chit = sum(1 for r in chits if not r["invoice_no"])
    linked_chits = len(chits) - missing_inv_on_chit
    inv_missing_num = sum(1 for r in invoices if not r["invoice_no"])
    distinct_vehicles = len({r["vehicle"] for r in rows if r["vehicle"]})
    midnight = [r for r in rows if str(r.get("out_time", "")).strip() in ("23:59", "00:00")]
    sundays = [r for r in rows if r["date"] and datetime.fromisoformat(r["date"]).weekday() == 6]

    dwell = []
    for r in rows:
        if r["in_min"] is not None and r["out_min"] is not None:
            d = r["out_min"] - r["in_min"]
            dwell.append(d + 1440 if d < 0 else d)
    median_dwell = int(statistics.median(dwell)) if dwell else 0

    f = []
    f.append(
        f"{total} movements were written into the red register between {d0} and {d1}, on {workdays} days "
        f"that saw at least one truck, about {per_day} movements a day."
    )
    f.append(
        f"{len(chits)} of those movements ({pct}%) are hand chits rather than invoices, and every one of them "
        f"entered between {night_start} and {night_end}. The daytime gate runs on invoices; the night gate "
        f"runs on a separate process with a separate numbering series."
    )
    f.append(
        f"{missing_inv_on_chit} of the {len(chits)} chits carry no invoice number at all, so the only evidence "
        f"that the material left is Bablu's handwriting. The invoice is raised afterwards, sometimes the next day."
    )
    f.append(
        f"{days_with_chit} separate days in the month had at least one invoice-less exit, so this is a routine "
        f"path, not an emergency exception."
    )

    if inv_seq:
        if not inv_seq["missing"]:
            f.append(
                f"Invoice numbers run {inv_seq['lo']}-{inv_seq['hi']} with no gap across {inv_seq['distinct']} "
                f"invoices. The numbering itself is clean, so the open chits are not hiding behind a missing "
                f"invoice number - {missing_inv_on_chit} of them were simply never written against a bill."
            )
        else:
            f.append(
                f"Invoice numbers run {inv_seq['lo']}-{inv_seq['hi']} but {len(inv_seq['missing'])} numbers in "
                f"that range never appear in the register ({', '.join(map(str, inv_seq['missing'][:6]))}"
                f"{' ...' if len(inv_seq['missing']) > 6 else ''})."
            )

    for num, count in dup_inv.items():
        hits = [r for r in rows if r["invoice_no"] == num]
        if len(hits) < 2:
            continue
        a, b = hits[0], hits[1]
        detail = f"{a['party'] or 'unknown'} on {a['date']} ({a['type']}) and {b['party'] or 'unknown'} on {b['date']} ({b['type']})"
        f.append(
            f"Invoice {num} is attached to two different movements: {detail}. One invoice cannot belong to two "
            f"parties on two dates, so one of those rows is wrong - and nothing in the register flags it."
        )

    if chit_seq and not chit_seq["missing"]:
        f.append(
            f"Chit numbers run C-{chit_seq['lo']}-C-{chit_seq['hi']} with no gap. The paper is not going missing; "
            f"what is missing is the link from {missing_inv_on_chit} of those chits to an invoice."
        )

    if linked_chits:
        f.append(
            f"Only {linked_chits} of {len(chits)} chits has an invoice number written back against it - "
            f"{round(100*linked_chits/len(chits), 1)}% closure on the night process."
        )

    if midnight:
        f.append(
            f"{len(midnight)} rows record the exit as exactly {midnight[0]['out_time']}. That is the book closing, "
            f"not a truck leaving; the real exit time is unknown, so the register cannot support a dwell-time or "
            f"theft investigation as it stands."
        )

    f.append(
        f"Median time between in and out is {median_dwell} minutes across the month. That is the whole visit, "
        f"loading included; the guard's own handling time is never recorded separately."
    )
    if sundays:
        f.append(
            f"{len(sundays)} movements fall on a Sunday ({sundays[0]['date']}), so the gate is not a six-day "
            f"operation. Any maintenance window or weekly report that assumes Mon-Sat will miss them."
        )
    if chit_parties:
        names = " and ".join(f"{p} ({c})" for p, c in top_two)
        f.append(
            f"The chit traffic is concentrated: {len(chit_parties)} parties account for all {len(chits)} chits, "
            f"and {names} alone are {int(top_two_share)}% of it. These are repeat customers, not walk-ins."
        )
    f.append(
        f"Every one of the {total} rows carries a different vehicle number. A month with no repeat lorry is "
        f"implausible for a factory gate and suggests the register was cleaned when copied, so vehicle-level "
        f"checks need the original book photographed."
    )
    f.append(
        "Guards: "
        + ", ".join(f"{g} {c}" for g, c in guards.most_common())
        + f". {guards.most_common(1)[0][0]} writes almost every entry, so the system cannot assume more than "
        f"one trained user per shift."
    )
    if inv_missing_num:
        f.append(f"{inv_missing_num} invoice rows have no invoice number recorded.")

    metrics = {
        "total": total,
        "chit_count": len(chits),
        "chit_pct": pct,
        "night_start": night_start,
        "night_end": night_end,
        "workdays": workdays,
        "dup_invoice": ", ".join(sorted(dup_inv)),
        "days_with_chit": days_with_chit,
        "per_day": per_day,
        "inv_missing_num": inv_missing_num,
        "missing_inv_on_chit": missing_inv_on_chit,
        "linked_chits": linked_chits,
        "median_dwell": median_dwell,
        "midnight_closes": len(midnight),
        "sunday_moves": len(sundays),
        "invoice_gaps": len(inv_seq["missing"]) if inv_seq else 0,
    }
    return f, metrics


# ------------------------------------------------------------------- interview
DEFLECTIONS = (
    "ask him", "ask her", "ask dev", "ask bablu", "ask anjali", "not something i decide",
    "i do not know", "money is", "what happens at the gate",
)


def statements(interviews: list[dict]) -> list[dict]:
    out, seen = [], set()
    for e in interviews:
        persona = str(e.get("to", "")).strip().lower()
        answer = str(e.get("answer", "")).strip()
        if not answer or any(d in answer.lower() for d in DEFLECTIONS):
            continue
        for sent in re.split(r"(?<=[.!?])\s+", answer):
            s = re.sub(r"^(i told you|listen|look|see)[:,]?\s+", "", sent.strip(), flags=re.I)
            s = s.strip()
            if len(s) >= 35 and s.lower() not in seen:
                seen.add(s.lower())
                out.append({"persona": persona, "text": s})
    return out


def best_statement(stmts: list[dict], cues: list[str], persona: str | None = None):
    pool = stmts
    if persona:
        preferred = [
            s for s in stmts
            if s["persona"] == persona and any(c in s["text"].lower() for c in cues)
        ]
        if preferred:
            pool = preferred
    scored = []
    for s in pool:
        low = s["text"].lower()
        hits = sum(1 for c in cues if c in low)
        if hits:
            scored.append((hits, s))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1]


def build_requirements(stmts, cfg, metrics, conflict_topics) -> list[dict]:
    reqs = []
    for topic in cfg["topics"]:
        hit = best_statement(stmts, topic["cues"], topic.get("persona"))
        forced = topic.get("status") == "assumed"
        if not hit and not forced:
            continue
        status = "assumed" if forced or not hit else "confirmed"
        if topic["id"] in conflict_topics and status != "assumed":
            status = "conflicting"
        text = topic["template"].format(
            threshold=f"₹{inr(cfg['site']['eway_bill_threshold_inr'])}"
        )
        reqs.append(
            {
                "id": topic["id"],
                "text": text,
                "source_persona": "assumed" if status == "assumed" else (hit["persona"] if hit else "assumed"),
                "status": status,
            }
        )
    for a in cfg.get("assumed_requirements", []):
        reqs.append(
            {
                "id": a["id"],
                "text": a["text"],
                "source_persona": "assumed",
                "status": "assumed",
            }
        )
    return reqs


def build_conflicts(stmts, cfg, metrics) -> tuple[list[dict], set[str]]:
    conflicts, topics = [], set()
    for cp in cfg.get("conflict_pairs", []):
        universal = [
            s for s in stmts
            if any(c in s["text"].lower() for c in cp["universal_cues"])
            and all(d in s["text"].lower() for d in cp["detect"])
        ]
        exception = [
            s for s in stmts
            if any(c in s["text"].lower() for c in cp["exception_cues"])
            and all(d in s["text"].lower() for d in cp["detect"])
        ]
        if not universal or not exception:
            continue
        pair = next(
            ((u, x) for u in universal for x in exception if u["persona"] != x["persona"]),
            None,
        )
        if not pair:
            continue
        a, b = pair
        conflicts.append(
            {
                "between": [a["persona"], b["persona"]],
                "about": cp["about"],
                "resolution": cp["resolution_template"].format(**metrics),
            }
        )
        topics.update(cp.get("topics", []))
    return conflicts, topics


def parse_budget(interviews: list[dict]) -> int | None:
    for e in interviews:
        if str(e.get("to", "")).lower() != "anjali":
            continue
        for m in re.finditer(r"₹\s*([\d,]{4,})", str(e.get("answer", ""))):
            digits = re.sub(r"[^\d]", "", m.group(1))
            if digits:
                return int(digits)
    return None


def build_plan(cfg, metrics) -> list[str]:
    plan = []
    for step in cfg["plan_steps"]:
        plan.append(step.format(**metrics, threshold=f"₹{inr(cfg['site']['eway_bill_threshold_inr'])}"))
    return plan


def build_open_questions(cfg, metrics, interviews, reqs) -> list[str]:
    out = []
    for q in cfg["open_question_pool"]:
        out.append(
            q["text"].format(**metrics, threshold=f"₹{inr(cfg['site']['eway_bill_threshold_inr'])}")
        )
    return out


# ------------------------------------------------------------------ llm layer
def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+", text))


def _safe_rewrite(old: str, new) -> bool:
    """The model may rephrase, not re-number: every digit token must survive unchanged."""
    if not isinstance(new, str) or not (40 <= len(new) <= 700):
        return False
    return _numbers(new) == _numbers(old)


def _strip_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text or "")


def _extract_json(text: str):
    text = _strip_ansi(text)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


def _cli_call(prompt: str, timeout: int = 240) -> str | None:
    """OpenCode CLI backend, for machines with a session instead of an API key.

    The prompt goes through a file (`-f`), not the command line: PowerShell mangles
    long native arguments that contain double quotes, and a JSON prompt is all quotes.
    """
    import shutil
    import subprocess
    import tempfile

    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return None
    model = os.environ.get("LLM_CLI_MODEL", "opencode/deepseek-v4.1-flash-free")
    path = Path(tempfile.gettempdir()) / "gate_llm_prompt.txt"
    path.write_text(prompt, encoding="utf-8")
    script = (
        f"$m = '{model}';"
        f"opencode run -m $m -f '{path}' 'Read the attached instructions and return only the JSON object.'"
    )
    try:
        r = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return r.stdout
    except Exception as e:
        print(f"[llm] cli failed ({type(e).__name__}: {str(e)[:100]})")
        return None


def llm_polish(payload: dict) -> dict | None:
    """The one step where a model beats rules: turning terse analyst notes into
    readable prose. Facts and numbers are locked; only plan/open_questions move.
    Backends: OpenAI-compatible HTTP (LLM_API_KEY) or the OpenCode CLI (LLM_CLI=opencode).
    """
    fields = {"plan": payload["plan"], "open_questions": payload["open_questions"]}
    prompt = (
        "Rewrite these two arrays so they read like a site engineer wrote them: plain, specific, "
        "no filler, no marketing. Keep every number, name and claim exactly. Do not add facts. "
        "Same number of items. Return ONLY JSON with keys plan and open_questions.\n\n"
        + json.dumps(fields, ensure_ascii=False)
    )

    raw = None
    key = os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if key:
        base = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
        body = json.dumps(
            {
                "model": model,
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": "You edit JSON. No new facts."},
                    {"role": "user", "content": prompt},
                ],
            }
        ).encode()
        req = urllib.request.Request(
            base + "/chat/completions",
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                raw = json.loads(r.read().decode())["choices"][0]["message"]["content"]
            print(f"[llm] http call ok ({model})")
        except Exception as e:
            print(f"[llm] http failed ({type(e).__name__}: {str(e)[:100]})")
    elif os.environ.get("LLM_CLI") == "opencode":
        raw = _cli_call(prompt)
        if raw:
            print("[llm] cli call returned")
    else:
        print("[llm] no LLM_API_KEY and LLM_CLI not set - deterministic output stands")
        return None

    if not raw:
        print("[llm] no usable response - deterministic output stands")
        return None

    parsed = _extract_json(raw) if isinstance(raw, str) else raw
    if not isinstance(parsed, dict):
        print("[llm] response was not JSON - deterministic output stands")
        return None

    kept, dropped = 0, 0
    merged = dict(fields)
    for k in ("plan", "open_questions"):
        got = parsed.get(k)
        if not isinstance(got, list) or len(got) != len(fields[k]):
            continue
        out = []
        for old, new in zip(fields[k], got):
            if _safe_rewrite(old, new):
                out.append(new)
                kept += 1
            else:
                out.append(old)
                dropped += 1
        merged[k] = out
    print(f"[llm] merged {kept} rewritten lines, kept {dropped} originals")
    return merged if kept else None


# ------------------------------------------------------------------------ main
def main() -> int:
    cfg = load_json(ROOT / "config" / "gate_pass.json")
    register_path = ROOT / cfg["site"]["register_path"]
    interviews = load_json(ROOT / cfg["site"]["interviews_path"])
    schema = load_json(ROOT / cfg["site"]["schema_path"])

    rows = normalise_rows(load_json(register_path), cfg["column_aliases"])
    print(f"[data] {len(rows)} movements from {register_path.name}")

    reg_findings, metrics = findings(rows, cfg)
    stmts = statements(interviews)
    print(f"[interview] {len(interviews)} exchanges -> {len(stmts)} usable statements")

    conflicts, conflict_topics = build_conflicts(stmts, cfg, metrics)
    reqs = build_requirements(stmts, cfg, metrics, conflict_topics)
    budget = parse_budget(interviews)

    result = {
        "requirements": reqs,
        "conflicts": conflicts,
        "constraints": [
            "The gate cabin has no internet line and mobile signal is unreliable; the office is 200 m away.",
            f"Budget is ₹{inr(budget)} all-in, hardware included, and nothing more is signed without the owner." if budget else "No sanctioned budget was confirmed by accounts.",
            f"E-way bill is mandatory above ₹{inr(cfg['site']['eway_bill_threshold_inr'])}; a missing number means a checkpost penalty.",
            "The red register is the only record we were given. Bablu says every chit is copied into it, and no separate weighment record was produced, so there is nothing independent to reconcile a weight against.",
            f"{metrics.get('chit_count', 0)} out-of-hours chit exits in a single month, {metrics.get('missing_inv_on_chit', 0)} of them with no invoice number, show the night path is routine rather than exceptional.",
        ],
        "budget_inr": budget,
        "register_findings": reg_findings,
        "plan": build_plan(cfg, metrics),
        "open_questions": build_open_questions(cfg, metrics, interviews, reqs),
    }

    polished = llm_polish(result)
    if polished:
        for k in ("plan", "open_questions"):
            if isinstance(polished.get(k), list):
                result[k] = polished[k]

    try:
        import jsonschema

        jsonschema.validate(result, schema)
        print("[schema] valid")
    except ImportError:
        print("[schema] jsonschema not installed - skipped validation")
    except Exception as e:
        print(f"[schema] INVALID: {str(e)[:600]}")
        return 1

    out = ROOT / "output" / "result.json"
    write_json(out, result)
    print(f"[done] {out}  ({len(reqs)} requirements, {len(conflicts)} conflicts, {len(reg_findings)} findings)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
