"""打包入口：被 PyInstaller 冻结后由 Electron 启动。"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8123")))
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)  # noqa: SLF001
        os.chdir(base)
        sys.path.insert(0, str(base))
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

    import uvicorn  # noqa: PLC0415

    from app import app  # noqa: PLC0415

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
