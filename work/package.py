from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent.parent
output = root / "outputs" / "krikbuzz-live-source.zip"
files = [root / name for name in [
    "README.md", ".gitignore", ".env.example", "render.yaml",
    "frontend/package.json", "frontend/package-lock.json",
    "frontend/index.html", "frontend/tsconfig.json", "frontend/vite.config.ts",
    "frontend/tailwind.config.js", "frontend/postcss.config.js",
    "frontend/.env.example", "frontend/vercel.json", "backend/requirements.txt",
    "work/realtime_check.py", "work/smoke_check.py"
]]
for folder, pattern in [("backend", "*.py"), ("tests", "*.py"), ("frontend/src", "*"), ("frontend/public", "*")]:
    files.extend(p for p in (root / folder).rglob(pattern) if p.is_file())
with ZipFile(output, "w", ZIP_DEFLATED) as archive:
    for file in files:
        if file.exists():
            archive.write(file, file.relative_to(root))
print(output)
