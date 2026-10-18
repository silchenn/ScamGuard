"""本地黑名单 + 用户举报。

blocklist.json 由维护者人工审核后更新；用户通过机器人 /report 提交的内容只进入
reports.jsonl 待审核，不会自动拉黑（防止有人恶意举报正常网站或号码）。
"""
from __future__ import annotations

import hashlib
import json
import time
from functools import lru_cache
from pathlib import Path

from .config import settings


@lru_cache(maxsize=1)
def _load(path_str: str) -> dict[str, set[str]]:
    path = Path(path_str)
    if not path.exists():
        return {"domains": set(), "phones": set(), "wallets": set()}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        "domains": {d.lower().strip() for d in raw.get("domains", [])},
        "phones": {p.strip() for p in raw.get("phones", [])},
        "wallets": {w.strip() for w in raw.get("wallets", [])},
    }


def get(kind: str) -> set[str]:
    return _load(str(settings.blocklist_path))[kind]


def reload() -> None:
    _load.cache_clear()


def submit_report(target: str, note: str, reporter_id: int | str | None) -> None:
    """记录一条待审核举报。举报人 ID 只存哈希，不存原始 ID。"""
    rid = hashlib.sha256(str(reporter_id).encode()).hexdigest()[:16] if reporter_id else None
    entry = {"ts": int(time.time()), "target": target, "note": note, "reporter": rid, "status": "pending"}
    settings.reports_path.parent.mkdir(parents=True, exist_ok=True)
    with settings.reports_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
