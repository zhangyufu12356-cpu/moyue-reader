import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "dist" / "MoYueReader" / "MoYueReader.exe"
OUT = ROOT / "package_smoke3"
DATA = ROOT / "package_data3"
RUNTIME_TEMP = ROOT / ".run_temp"
OUT.mkdir(parents=True, exist_ok=True)
DATA.mkdir(parents=True, exist_ok=True)
RUNTIME_TEMP.mkdir(parents=True, exist_ok=True)
for directory in (OUT, DATA):
    for child in directory.iterdir():
        if child.is_file():
            child.unlink(missing_ok=True)

env = dict(os.environ)
env["TEMP"] = str(RUNTIME_TEMP)
env["TMP"] = str(RUNTIME_TEMP)

cmd = [str(EXE), "--smoke-test", str(OUT), "--data-dir", str(DATA)]
print("LAUNCH", cmd, flush=True)
start = time.time()
with open(ROOT / "package_stdout.log", "wb") as out, open(ROOT / "package_stderr.log", "wb") as err:
    proc = subprocess.Popen(cmd, cwd=str(ROOT), stdout=out, stderr=err, stdin=subprocess.DEVNULL, env=env)
    print("PID", proc.pid, flush=True)
    last = -1
    while time.time() - start < 180:
        code = proc.poll()
        if code is not None:
            print("EXIT", code, "in", round(time.time() - start, 1), "s", flush=True)
            break
        elapsed = int(time.time() - start)
        if elapsed != last and elapsed % 5 == 0:
            files = [p.name for p in OUT.iterdir()]
            print("WAIT", elapsed, "files", files, flush=True)
            last = elapsed
        time.sleep(0.5)
    else:
        print("TIMEOUT", flush=True)
        proc.kill()
        try:
            proc.wait(timeout=10)
        except Exception:
            pass
        code = -999

print("FILES", sorted((p.name, p.stat().st_size) for p in OUT.iterdir()), flush=True)
if (OUT / "smoke-ok.txt").exists():
    print((OUT / "smoke-ok.txt").read_text(encoding="utf-8"), flush=True)
if (OUT / "smoke-error.txt").exists():
    print((OUT / "smoke-error.txt").read_text(encoding="utf-8"), flush=True)
print("DATA", sorted(str(p.relative_to(DATA)) for p in DATA.rglob("*")), flush=True)
sys.exit(0 if code == 0 else 1)
