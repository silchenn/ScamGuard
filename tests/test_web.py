import types

import pytest
from fastapi.testclient import TestClient

from antiscam.wallet_checker import USDT_TRC20
from web.app import _last_query, app


@pytest.fixture
def client():
    # 用 context manager 进入才会触发 lifespan（创建 app.state.http），
    # 否则 /api/check 在线请求所需的 httpx.AsyncClient 不存在。
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    # TestClient 里所有请求都来自同一个假 IP（"testclient"），不清空的话
    # 跑第二个测试就会被 web/app.py 自己的冷却限流拦下来。
    _last_query.clear()
    yield


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_index_served(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "防骗查询" in res.text


def test_check_empty_text_is_rejected(client):
    res = client.post("/api/check", json={"text": ""})
    assert res.status_code == 422  # min_length=1


def test_check_no_entities_offline(client):
    res = client.post("/api/check", json={"text": "你好，今天天气不错", "offline": True})
    assert res.status_code == 200
    data = res.json()
    assert data["empty"] is True
    assert data["findings"] == []


def test_check_phishing_url_offline(client):
    res = client.post("/api/check", json={
        "text": "上 binance-vip.top 入金，客服 +855 12 345 678",
        "offline": True,
    })
    assert res.status_code == 200
    data = res.json()
    kinds = {f["kind"] for f in data["findings"]}
    assert "url" in kinds and "phone" in kinds
    url_finding = next(f for f in data["findings"] if f["kind"] == "url")
    assert url_finding["level"] == "high"
    assert "binance" in " ".join(url_finding["reasons"])
    # 链接必须被 defang，避免用户在结果页里手滑点进诈骗网站
    assert url_finding["display_target"].startswith("hxxp")
    assert "[.]" in url_finding["display_target"]


def test_check_valid_wallet_offline(client):
    res = client.post("/api/check", json={"text": f"打到 {USDT_TRC20}", "offline": True})
    data = res.json()
    assert any(f["kind"] == "wallet" and f["target"] == USDT_TRC20 for f in data["findings"])


def test_check_force_job(client):
    res = client.post("/api/check", json={
        "text": "招聘客服，底薪2万，包吃住，到柬埔寨西港上班，护照由公司统一保管，到了再签合同",
        "offline": True,
        "force_job": True,
    })
    data = res.json()
    assert any(f["kind"] == "job" for f in data["findings"])


def test_report_endpoint(client, tmp_path, monkeypatch):
    from antiscam import blocklist

    # settings 是 frozen dataclass，改不了单个字段；连 blocklist 引用的 settings
    # 名字一起换掉一个只带 reports_path 的替身，submit_report 只用到这一个字段。
    report_path = tmp_path / "reports.jsonl"
    monkeypatch.setattr(blocklist, "settings", types.SimpleNamespace(reports_path=report_path))

    res = client.post("/api/report", json={"target": "binance-vip.top", "note": "诈骗网站"})
    assert res.status_code == 200
    assert res.json()["ok"] is True
    assert report_path.exists()
    assert "binance-vip.top" in report_path.read_text(encoding="utf-8")


def test_rate_limit_returns_429(client):
    payload = {"text": "测试一下 example.com", "offline": True}
    first = client.post("/api/check", json=payload)
    assert first.status_code == 200
    second = client.post("/api/check", json=payload)
    assert second.status_code == 429
