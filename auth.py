"""One-time gate auth: Ed25519 key -> redeem -> sign challenge -> token -> brief.

Writes:
  gate.key   private key (git-ignored, never zipped)
  gate.pub   public key
  token.json {"access_token": ..., "expires_at": ...}
  brief.json {"brief_text": ..., "output_schema": ...}
"""
import asyncio
import base64
import json
import sys
import urllib.request
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

CODE = "TH-7CFB-MW48"
MCP_URL = "https://careers.potionlabs.ai/mcp"
TOKEN_URL = "https://careers.potionlabs.ai/token"
ROOT = Path(__file__).resolve().parent
KEY_PATH = ROOT / "gate.key"
PUB_PATH = ROOT / "gate.pub"
TOKEN_PATH = ROOT / "token.json"
BRIEF_PATH = ROOT / "brief.json"


def result_text(res) -> str:
    parts = []
    for c in (getattr(res, "content", None) or []):
        t = getattr(c, "text", None)
        if t:
            parts.append(t)
    if not parts:
        sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
        if sc:
            parts.append(json.dumps(sc))
    return "\n".join(parts)


def load_key() -> Ed25519PrivateKey:
    if KEY_PATH.exists():
        print(f"[key] reusing {KEY_PATH.name}")
        return serialization.load_pem_private_key(KEY_PATH.read_bytes(), password=None)
    key = Ed25519PrivateKey.generate()
    KEY_PATH.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    PUB_PATH.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    print(f"[key] generated {KEY_PATH.name} / {PUB_PATH.name}")
    return key


def post_json(url: str, payload: dict) -> dict:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


async def call_tool(name: str, args: dict, token: str | None = None) -> str:
    headers = {"X-Code": CODE}
    headers["Authorization"] = f"Bearer {token}" if token else f"Bearer {CODE}"
    hc = create_mcp_http_client(headers=headers)
    async with hc:
        async with streamable_http_client(MCP_URL, http_client=hc) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()
                res = await s.call_tool(name, args)
                return result_text(res)


async def main() -> int:
    key = load_key()
    pub_pem = PUB_PATH.read_text()

    print("[redeem] calling...")
    raw = await call_tool("redeem", {"code": CODE, "public_key": pub_pem})
    print(raw[:2000])
    data = json.loads(raw)
    if "challenge" not in data:
        print("[redeem] FAILED: no challenge in response", file=sys.stderr)
        return 1

    challenge = base64.b64decode(data["challenge"])
    signature = base64.b64encode(key.sign(challenge)).decode()
    print(f"[sign] signed {len(challenge)} raw bytes -> {len(signature)} b64 chars")

    print("[token] exchanging signature...")
    tok = post_json(TOKEN_URL, {"code": CODE, "signature": signature})
    if "access_token" not in tok:
        print(f"[token] FAILED: {tok}", file=sys.stderr)
        return 1
    TOKEN_PATH.write_text(json.dumps(tok, indent=2))
    print(f"[token] OK, expires_at={tok.get('expires_at')}")

    print("[brief] fetching...")
    brief_raw = await call_tool("get_brief", {}, token=tok["access_token"])
    BRIEF_PATH.write_text(brief_raw)
    print("=" * 70)
    print(brief_raw[:12000])
    print("=" * 70)
    print(f"[saved] {BRIEF_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
