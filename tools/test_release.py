import json
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIP = ROOT / "release" / "墨阅-1.3.0-win64.zip"
APP = ROOT / "release" / "墨阅"
TEST = ROOT / "release_test"
OUT = ROOT / "release_smoke"
DATA = ROOT / "release_smoke_data"

if TEST.exists():
    shutil.rmtree(TEST, ignore_errors=True)
TEST.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(ZIP) as archive:
    names = archive.namelist()
    print("ZIP_ENTRIES", len(names), flush=True)
    archive.extractall(TEST)
EXTRACTED = TEST / "墨阅" / "墨阅.exe"
print("EXTRACTED", EXTRACTED, EXTRACTED.exists(), flush=True)
assert EXTRACTED.is_file()
assert (TEST / "墨阅" / "_internal").is_dir()
assert (TEST / "墨阅" / "使用说明.txt").is_file()
assert (TEST / "墨阅" / "LICENSES" / "LXGW-WenKai-OFL.txt").is_file()

OUT.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)
cmd = [str(EXTRACTED), "--smoke-test", str(OUT), "--data-dir", str(DATA)]
print("RUN", cmd, flush=True)
proc = subprocess.Popen(cmd, cwd=str(EXTRACTED.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
deadline = time.time() + 60
while time.time() < deadline and proc.poll() is None:
    time.sleep(0.5)
code = proc.poll()
print("EXIT", code, flush=True)
if code is None:
    proc.kill()
    sys.exit(1)
print("FILES", sorted((p.name, p.stat().st_size) for p in OUT.iterdir()), flush=True)
ok = OUT / "smoke-ok.txt"
if not ok.is_file():
    error = OUT / "smoke-error.txt"
    print(error.read_text(encoding="utf-8") if error.is_file() else "NO_SMOKE_REPORT", flush=True)
    sys.exit(1)
print(ok.read_text(encoding="utf-8"), flush=True)
library = json.loads((DATA / "library.json").read_text(encoding="utf-8"))
print("BOOK_PATH", library["books"][0]["path"], flush=True)
assert Path(library["books"][0]["path"]).is_file()
print("RELEASE_OK", flush=True)
sys.exit(0)
