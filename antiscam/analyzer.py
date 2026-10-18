"""把一段用户输入拆成多个目标，并发检测，汇总成一份报告。"""
from __future__ import annotations

import asyncio

import httpx

from .config import settings
from .extract import extract
from .job_detector import check_job, looks_like_job_ad
from .models import Report
from .phone_checker import check_phone
from .url_checker import check_url
from .wallet_checker import check_wallet

MAX_TARGETS = 10  # 防止一次粘贴几百个链接把机器人拖垮


async def analyze_text(text: str, client: httpx.AsyncClient | None = None, online: bool = True,
                       force_job: bool = False) -> Report:
    ent = extract(text, settings.default_region)
    own_client = online and client is None
    if own_client:
        client = httpx.AsyncClient(timeout=settings.http_timeout, headers={"User-Agent": "antiscam-toolkit/0.1"})
    try:
        tasks = [check_url(u, client, online) for u in ent.urls[:MAX_TARGETS]]
        tasks += [check_wallet(c, a, client, online) for c, a in ent.wallets[:MAX_TARGETS]]
        url_wallet = await asyncio.gather(*tasks)
    finally:
        if own_client:
            await client.aclose()

    report = Report(findings=list(url_wallet))
    report.findings += [check_phone(p) for p in ent.phones[:MAX_TARGETS]]
    if force_job or looks_like_job_ad(text):
        report.findings.append(check_job(text))
    report.findings.sort(key=lambda f: f.score, reverse=True)
    return report
