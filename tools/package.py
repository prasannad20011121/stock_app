"""Makes release/stock-analyser.zip to give to friends. Your keys, prices and watchlist are never included."""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["start.bat", "autostart.bat", "README.md", ".env.example", "backend/requirements.txt"]
FOLDERS = ["backend/app", "frontend/dist"]
NEVER = {".env", "stocks.db"}


def main() -> None:
    npm = shutil.which("npm")
    if npm:
        subprocess.run([npm, "run", "build"], cwd=ROOT / "frontend", check=True)
    if not (ROOT / "frontend/dist/index.html").exists():
        sys.exit("The screens are not built. Install Node.js, run 'npm install' in the frontend folder, and try again.")
    out = ROOT / "release" / "stock-analyser.zip"
    out.parent.mkdir(exist_ok=True)
    paths = [ROOT / f for f in FILES] + [p for d in FOLDERS for p in sorted((ROOT / d).rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    if any(p.name in NEVER for p in paths):
        sys.exit("Stopped: a private file was about to be included.")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in paths:
            z.write(p, Path("stock-analyser") / p.relative_to(ROOT))
    print(f"\nMade {out} ({out.stat().st_size / 1024:.0f} KB, {len(paths)} files).\nIt has no keys and no data. Each friend's copy downloads its own.")


main()
