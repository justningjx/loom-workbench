"""首次启动时把 seed/ 下的示例文档灌进知识库，保证打开就能用。"""
from __future__ import annotations

from pathlib import Path

from . import rag, store

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"
TARGET = {"团队手册.md": "ws_handbook", "产品FAQ.md": "ws_handbook", "竞品速览.md": "ws_notes"}


def run() -> None:
    if (store.one("SELECT COUNT(*) AS c FROM documents") or {"c": 0})["c"] > 0:
        return
    if not SEED_DIR.exists():
        return
    for path in sorted(SEED_DIR.glob("*.md")):
        ws = TARGET.get(path.name, "ws_notes")
        try:
            text = path.read_text("utf-8")
            store.add_doc(ws, path.name, path.stat().st_size, str(path), rag.split_text(text))
        except Exception:  # noqa: BLE001
            continue