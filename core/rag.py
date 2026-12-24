"""极简 RAG：段落感知切块 + 纯 Python BM25（中英文混排友好），零外部依赖。"""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

from . import store

CJK = r"\u4e00-\u9fff"
_TOKEN_RE = re.compile(rf"[a-zA-Z0-9_]+|[{CJK}]")


def tokenize(text: str) -> list[str]:
    text = text.lower()
    raw = _TOKEN_RE.findall(text)
    tokens: list[str] = []
    buf: list[str] = []
    for t in raw:
        if re.match(rf"[{CJK}]", t):
            buf.append(t)
        else:
            if len(buf) > 1:
                tokens.extend("".join(buf[i:i + 2]) for i in range(len(buf) - 1))
            elif buf:
                tokens.append(buf[0])
            buf = []
            tokens.append(t)
    if len(buf) > 1:
        tokens.extend("".join(buf[i:i + 2]) for i in range(len(buf) - 1))
    elif buf:
        tokens.append(buf[0])
    return tokens


def split_text(text: str, size: int = 420, overlap: int = 70) -> list[str]:
    text = re.sub(r"\r\n?", "\n", text or "").strip()
    if not text:
        return []
    paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    chunks: list[str] = []
    cur = ""
    for p in paras:
        if len(cur) + len(p) + 2 <= size:
            cur = f"{cur}\n\n{p}" if cur else p
            continue
        if cur:
            chunks.append(cur)
        if len(p) <= size:
            cur = p
        else:
            start = 0
            while start < len(p):
                chunks.append(p[start:start + size])
                start += size - overlap
            cur = ""
    if cur:
        chunks.append(cur)
    return [c.strip() for c in chunks if c.strip()]


def read_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader

            return "\n\n".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages)
        except Exception as exc:  # noqa: BLE001
            return f"[PDF 解析失败: {exc}]"
    if suffix == ".docx":
        try:
            import docx

            doc = docx.Document(str(path))
            return "\n\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception as exc:  # noqa: BLE001
            return f"[DOCX 解析失败: {exc}]"
    if suffix in (".html", ".htm"):
        html = path.read_text("utf-8", errors="ignore")
        return re.sub(r"<[^>]+>", " ", html)
    return path.read_text("utf-8", errors="ignore")


def search(query: str, workspace_ids: list[str] | None, k: int = 4) -> list[dict]:
    q_tokens = tokenize(query)
    if not q_tokens:
        return []
    if workspace_ids:
        placeholders = ",".join("?" for _ in workspace_ids)
        sql = (
            "SELECT c.id, c.text, c.idx, c.workspace_id, d.name AS doc, d.id AS doc_id "
            f"FROM chunks c JOIN documents d ON d.id=c.document_id WHERE c.workspace_id IN ({placeholders})"
        )
        rows = store.q(sql, workspace_ids)
    else:
        rows = store.q(
            "SELECT c.id, c.text, c.idx, c.workspace_id, d.name AS doc, d.id AS doc_id "
            "FROM chunks c JOIN documents d ON d.id=c.document_id"
        )
    if not rows:
        return []
    docs_tokens = [tokenize(r["text"]) for r in rows]
    avgdl = sum(len(t) for t in docs_tokens) / max(len(docs_tokens), 1)
    df: Counter = Counter()
    for toks in docs_tokens:
        for t in set(toks):
            df[t] += 1
    n = len(rows)
    k1, b = 1.5, 0.75
    scored = []
    for row, toks in zip(rows, docs_tokens):
        tf = Counter(toks)
        score = 0.0
        for t in q_tokens:
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            denom = tf[t] + k1 * (1 - b + b * len(toks) / max(avgdl, 1))
            score += idf * tf[t] * (k1 + 1) / denom
        if score > 0:
            scored.append((score, row))
    scored.sort(key=lambda s: -s[0])
    out = []
    for score, row in scored[:k]:
        out.append(
            {
                "doc": row["doc"],
                "doc_id": row["doc_id"],
                "chunk": row["idx"],
                "workspace_id": row["workspace_id"],
                "text": row["text"],
                "score": round(score, 3),
                "snippet": row["text"][:220].replace("\n", " "),
            }
        )
    return out


def context_block(hits: list[dict]) -> str:
    if not hits:
        return ""
    parts = ["以下是知识库检索到的资料，回答时用 [n] 标注来源："]
    for i, h in enumerate(hits, 1):
        parts.append(f"[{i}] 《{h['doc']}》第{h['chunk'] + 1}段：\n{h['text'][:1200]}")
    return "\n\n".join(parts)