import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "submission.zip"

INCLUDE = [
    ".git",
    ".gitattributes",
    ".gitignore",
    "README.md",
    "run.sh",
    "writeup.txt",
    "requirements.txt",
    "solve.py",
    "auth.py",
    "interview.py",
    "fetch_data.py",
    "status.py",
    "submit.py",
    "questions.json",
    "interviews.json",
    "schema.json",
    "brief.json",
    "config",
    "data",
    "output",
]
SKIP_PARTS = {".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", ".mypy_cache"}
SKIP_NAMES = {"gate.key", "gate.pub", "token.json", "submission.zip", "make_zip.py"}


def wanted(p: Path) -> bool:
    if any(part in SKIP_PARTS for part in p.parts):
        return False
    if p.name in SKIP_NAMES or p.suffix in {".pyc", ".tmp"}:
        return False
    return True


files = []
for entry in INCLUDE:
    p = ROOT / entry
    if p.is_file():
        if wanted(p):
            files.append(p)
    elif p.is_dir():
        files.extend(f for f in p.rglob("*") if f.is_file() and wanted(f))

with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for f in sorted(files):
        rel = f.relative_to(ROOT).as_posix()
        info = zipfile.ZipInfo(rel)
        info.compress_type = zipfile.ZIP_DEFLATED
        mode = 0o755 if rel == "run.sh" else 0o644
        info.external_attr = (mode & 0xFFFF) << 16
        z.writestr(info, f.read_bytes())

size = OUT.stat().st_size
print(f"{OUT.name}: {size:,} bytes, {len(files)} files")
for f in sorted(files)[:12]:
    print("  ", f.relative_to(ROOT).as_posix())
print("  ...")
mandatory = {"run.sh", "output/result.json"}
names = {f.relative_to(ROOT).as_posix() for f in files}
print("mandatory present:", mandatory <= names)
print(".git entries:", sum(1 for n in names if n.startswith(".git/")))
