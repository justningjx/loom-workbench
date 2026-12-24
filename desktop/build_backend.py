"""把 Python 后端打成单文件可执行程序（放到 desktop/backend-dist）。"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

# Windows 控制台默认不是 UTF-8，日志里出现中文会直接抛 UnicodeEncodeError
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "backend-dist"


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pyinstaller"], check=True)

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    sep = os.pathsep  # Windows 用 ; 其他用 :
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile",
        "--name", "loom-backend",
        "--distpath", str(OUT),
        "--workpath", str(HERE / "build-tmp"),
        "--specpath", str(HERE / "build-tmp"),
        "--paths", str(ROOT),
        "--add-data", f"{ROOT / 'web'}{sep}web",
        "--add-data", f"{ROOT / 'seed'}{sep}seed",
        "--collect-all", "uvicorn",
        "--collect-submodules", "fastapi",
        "--hidden-import", "uvicorn.logging",
        "--hidden-import", "uvicorn.loops.auto",
        "--hidden-import", "uvicorn.protocols.http.auto",
        "--hidden-import", "uvicorn.protocols.websockets.auto",
        "--hidden-import", "uvicorn.lifespan.on",
        str(HERE / "backend_entry.py"),
    ]
    print("[pyinstaller] " + " ".join(args))
    subprocess.run(args, check=True, cwd=ROOT)
    exe = OUT / ("loom-backend.exe" if os.name == "nt" else "loom-backend")
    if exe.exists():
        exe.chmod(0o755)
        print(f"[ok] backend binary: {exe}  ({exe.stat().st_size / 1048576:.1f} MB)")
        return 0
    print("[fail] binary not produced")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
