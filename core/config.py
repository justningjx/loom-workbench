"""Loom 运行时配置：本地 JSON 持久化 + 环境变量兜底。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("LOOM_DATA_DIR") or (BASE_DIR / "data"))
DATA_DIR.mkdir(exist_ok=True)
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
CONFIG_PATH = DATA_DIR / "config.json"

MODEL_PRESETS = [
    {
        "id": "volcengine",
        "label": "火山方舟 · 豆包",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "model": "doubao-seed-1-6-250615",
    },
    {"id": "deepseek", "label": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
    {"id": "openai", "label": "OpenAI", "base_url": "https://api.openai.com/v1", "model": "gpt-4.1-mini"},
    {"id": "moonshot", "label": "Moonshot Kimi", "base_url": "https://api.moonshot.cn/v1", "model": "kimi-k2-0905-preview"},
    {"id": "dashscope", "label": "阿里云百炼", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus"},
    {"id": "ollama", "label": "本地 Ollama", "base_url": "http://localhost:11434/v1", "model": "qwen3:8b"},
    {"id": "custom", "label": "自定义 OpenAI 兼容网关", "base_url": "", "model": ""},
]

DEFAULTS: dict[str, Any] = {
    "provider": "openai_compatible",
    "preset": "volcengine",
    "base_url": "https://ark.cn-beijing.volces.com/api/v3",
    "api_key": "",
    "model": "doubao-seed-1-6-250615",
    "temperature": 0.4,
    "max_steps": 6,
    "theme": "light",
    "accent": "indigo",
    "approval_mode": "high_risk",  # high_risk | all_tools | never
    "stream_delay": 12,  # 演示模式逐字速度(ms)
    "demo_mode": True,
    "persona_name": "Loom",
    "show_reasoning": True,
}


def _env_overrides(cfg: dict[str, Any]) -> dict[str, Any]:
    mapping = {
        "LOOM_API_KEY": "api_key",
        "LOOM_BASE_URL": "base_url",
        "LOOM_MODEL": "model",
        "OPENAI_API_KEY": "api_key",
    }
    for env, key in mapping.items():
        val = os.environ.get(env)
        if val:
            cfg[key] = val
    return cfg


def load() -> dict[str, Any]:
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(CONFIG_PATH.read_text("utf-8")))
        except Exception:
            pass
    return _env_overrides(cfg)


def public(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """给前端的配置：密钥打码，只暴露是否已填写。"""
    cfg = cfg or load()
    out = {k: v for k, v in cfg.items() if k != "api_key"}
    out["has_key"] = bool(cfg.get("api_key"))
    out["key_hint"] = ("sk-••••" + cfg["api_key"][-4:]) if cfg.get("api_key") else ""
    out["presets"] = MODEL_PRESETS
    out["live"] = bool(cfg.get("api_key")) and not cfg.get("demo_mode")
    return out


def save(patch: dict[str, Any]) -> dict[str, Any]:
    cfg = load()
    for k, v in patch.items():
        if k in ("presets", "has_key", "key_hint", "live"):
            continue
        cfg[k] = v
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8")
    return cfg