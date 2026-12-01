"""Interview harness. Appends Q&A to interviews.json; never repeats a question."""
import asyncio
import json
import sys
import time
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CODE = "TH-7CFB-MW48"
MCP_URL = "https://careers.potionlabs.ai/mcp"
ROOT = Path(__file__).resolve().parent
TOKEN = json.loads((ROOT / "token.json").read_text(encoding="utf-8"))["access_token"]
LOG = ROOT / "interviews.json"


def result_text(res) -> str:
    parts = [getattr(c, "text", "") or "" for c in (getattr(res, "content", None) or [])]
    return "\n".join(p for p in parts if p).strip()


def unwrap(raw: str) -> tuple[str, int | None]:
    try:
        d = json.loads(raw)
        return d.get("answer", raw), d.get("questions_left")
    except Exception:
        return raw, None


def save(log):
    tmp = LOG.with_suffix(".tmp")
    tmp.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(LOG)


def new_client():
    return create_mcp_http_client(
        headers={"Authorization": f"Bearer {TOKEN}", "X-Code": CODE}
    )


async def main(pairs):
    try:
        log = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    except (json.JSONDecodeError, UnicodeDecodeError):
        print("[warn] interviews.json unreadable, starting fresh")
        log = []
    asked = {e["question"].strip().lower() for e in log}
    todo = [(t, q) for t, q in pairs if q.strip().lower() not in asked]
    print(f"[plan] {len(todo)} new questions, {len(asked)} already answered")

    i = 0
    while i < len(todo):
        hc = new_client()
        try:
            async with hc:
                async with streamable_http_client(MCP_URL, http_client=hc) as (read, write):
                    async with ClientSession(read, write) as s:
                        await asyncio.wait_for(s.initialize(), 60)
                        while i < len(todo):
                            to, q = todo[i]
                            t0 = time.time()
                            res = await asyncio.wait_for(
                                s.call_tool("ask", {"to": to, "question": q}), 90
                            )
                            answer, left = unwrap(result_text(res))
                            log.append({"to": to, "question": q, "answer": answer})
                            save(log)
                            print(f"\n=== {to.upper()} === ({time.time()-t0:.0f}s, left: {left})")
                            print(f"Q: {q}\nA: {answer}")
                            i += 1
        except Exception as e:
            print(f"[reconnect] {type(e).__name__}: {str(e)[:300]}")
            if i < len(todo):
                print(f"[skip] {todo[i][1][:70]}")
                i += 1
            await asyncio.sleep(2)

    print(f"\n[saved] {LOG} ({len(log)} exchanges)")


if __name__ == "__main__":
    qfile = ROOT / "questions.json"
    pairs = [(x["to"], x["q"]) for x in json.loads(qfile.read_text(encoding="utf-8"))]
    asyncio.run(main(pairs))
