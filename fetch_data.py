"""Fetch fixtures by key and cache to data/<key>.*"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
CODE = "TH-7CFB-MW48"
MCP_URL = "https://careers.potionlabs.ai/mcp"
TOKEN = json.loads((ROOT / "token.json").read_text(encoding="utf-8"))["access_token"]


async def main(keys):
    hc = create_mcp_http_client(headers={"Authorization": f"Bearer {TOKEN}", "X-Code": CODE})
    async with hc:
        async with streamable_http_client(MCP_URL, http_client=hc) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()
                for k in keys:
                    try:
                        res = await asyncio.wait_for(s.call_tool("get_data", {"key": k}), 90)
                    except Exception as e:
                        print(f"[{k}] ERROR {type(e).__name__}: {str(e)[:200]}")
                        continue
                    txt = "\n".join(getattr(c, "text", "") or "" for c in (res.content or []))
                    print(f"\n===== {k} ===== ({len(txt)} chars)")
                    print(txt[:4000])
                    (DATA / f"{k}.txt").write_text(txt, encoding="utf-8")
                    try:
                        (DATA / f"{k}.json").write_text(
                            json.dumps(json.loads(txt), indent=2, ensure_ascii=False), encoding="utf-8"
                        )
                        print(f"[saved] data/{k}.json")
                    except Exception:
                        print(f"[saved] data/{k}.txt (not JSON)")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
