"""Submit the write-up against the uploaded zip. Run only after the portal upload."""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
CODE = "TH-7CFB-MW48"
MCP_URL = "https://careers.potionlabs.ai/mcp"
TOKEN = json.loads((ROOT / "token.json").read_text(encoding="utf-8"))["access_token"]
WRITEUP = (ROOT / "writeup.txt").read_text(encoding="utf-8")


async def main():
    hc = create_mcp_http_client(headers={"Authorization": f"Bearer {TOKEN}", "X-Code": CODE})
    async with hc:
        async with streamable_http_client(MCP_URL, http_client=hc) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()
                res = await s.call_tool("submit", {"writeup": WRITEUP})
                submitted = "\n".join(getattr(c, "text", "") or "" for c in (res.content or []))
                print(submitted)
                res = await s.call_tool("status", {})
                status = "\n".join(getattr(c, "text", "") or "" for c in (res.content or []))
                print("\n--- status ---")
                print(status)
                (ROOT / "receipt.json").write_text(
                    json.dumps({"submit": submitted, "status": status}, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                print("\n[receipt] receipt.json")


if __name__ == "__main__":
    asyncio.run(main())
