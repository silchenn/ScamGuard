"""从环境变量 / .env 读取配置。所有在线情报源都是可选的，没配 Key 就自动跳过。"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # dotenv 不是硬依赖
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
MODEL_DIR = ROOT / "models"


@dataclass(frozen=True)
class Settings:
    telegram_token: str | None = os.getenv("TELEGRAM_BOT_TOKEN")
    safe_browsing_key: str | None = os.getenv("GOOGLE_SAFE_BROWSING_KEY")
    urlhaus_key: str | None = os.getenv("URLHAUS_AUTH_KEY")
    trongrid_key: str | None = os.getenv("TRONGRID_API_KEY")
    # 不带国家码的号码按哪个地区解析（CN / VN / KH ...）
    default_region: str = os.getenv("DEFAULT_PHONE_REGION", "CN")
    http_timeout: float = float(os.getenv("HTTP_TIMEOUT", "8"))
    blocklist_path: Path = Path(os.getenv("BLOCKLIST_PATH", DATA_DIR / "blocklist.json"))
    reports_path: Path = Path(os.getenv("REPORTS_PATH", DATA_DIR / "reports.jsonl"))
    job_model_path: Path = Path(os.getenv("JOB_MODEL_PATH", MODEL_DIR / "job_clf.joblib"))


settings = Settings()
