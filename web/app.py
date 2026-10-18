"""防骗查询网页版。

  uvicorn web.app:app --reload --port 8000

和 bot.py / cli.py 一样，只是薄薄一层：接收文本 -> analyze_text -> 序列化成 JSON。
检测规则、打分、文案全部复用 antiscam 包，不在这里重复实现。
"""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from antiscam import blocklist
from antiscam.analyzer import analyze_text
from antiscam.config import settings
from antiscam.formatter import KIND_ZH, defang
from antiscam.models import Finding, Report

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("antiscam-web")

STATIC_DIR = Path(__file__).resolve().parent / "static"

COOLDOWN_SECONDS = 3  # 和 bot.py 的每用户冷却时间保持一致，防止有人把网页当免费的批量查询接口
MAX_TEXT_LEN = 5000

_last_query: dict[str, float] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(timeout=settings.http_timeout,
                                        headers={"User-Agent": "antiscam-toolkit/0.1"})
    yield
    await app.state.http.aclose()


app = FastAPI(title="防骗查询 - 网页版", lifespan=lifespan)


class CheckRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_TEXT_LEN)
    offline: bool = False
    force_job: bool = False


class ReportRequest(BaseModel):
    target: str = Field(..., min_length=1, max_length=500)
    note: str = Field("", max_length=500)


def _client_key(request: Request) -> str:
    # 没有 Telegram 那样的用户 ID，退而用请求方 IP 做限流 key；
    # 举报时同一个值会被 blocklist.submit_report 再哈希一次，不落原文。
    return request.client.host if request.client else "unknown"


def _rate_limit(key: str) -> None:
    now = time.monotonic()
    last = _last_query.get(key, 0.0)
    if now - last < COOLDOWN_SECONDS:
        raise HTTPException(status_code=429, detail="请求太频繁，请稍等几秒再试")
    _last_query[key] = now


def _serialize_finding(f: Finding) -> dict:
    return {
        "kind": f.kind,
        "kind_zh": KIND_ZH[f.kind],
        "target": f.target,
        # url 要去掉可点击性，避免用户在结果页里手滑点进诈骗网站
        "display_target": defang(f.target) if f.kind == "url" else f.target,
        "score": f.score,
        "level": f.level,
        "level_zh": f.level_zh,
        "reasons": f.reasons,
        "notes": f.notes,
    }


def _serialize_report(r: Report) -> dict:
    return {
        "empty": r.empty,
        "max_score": r.max_score,
        "findings": [_serialize_finding(f) for f in r.findings],
    }


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/api/check")
async def api_check(req: CheckRequest, request: Request) -> dict:
    _rate_limit(_client_key(request))
    try:
        report = await analyze_text(req.text, client=request.app.state.http,
                                     online=not req.offline, force_job=req.force_job)
    except Exception:
        log.exception("analysis failed")
        raise HTTPException(status_code=500, detail="检测时出错了，请稍后再试")
    return _serialize_report(report)


@app.post("/api/report")
async def api_report(req: ReportRequest, request: Request) -> dict:
    _rate_limit("report:" + _client_key(request))
    blocklist.submit_report(req.target, req.note, _client_key(request))
    return {
        "ok": True,
        "message": "已收到举报，审核后会加入黑名单。谢谢你帮助其他人避开陷阱！如果你已经被骗，请同时向警方报案。",
    }


# 放在最后挂载：静态文件 mount 会兜底所有未匹配的路径，必须在 /api/* 路由注册之后
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
