import asyncio
import json

import httpx
import pytest

from antiscam.analyzer import analyze_text
from antiscam.extract import extract
from antiscam.formatter import defang
from antiscam.phone_checker import check_phone
from antiscam.url_checker import check_url, check_url_offline
from antiscam.wallet_checker import USDT_TRC20, check_wallet

TRON_ADDR = USDT_TRC20  # 一个校验和正确的真实 TRON 地址


# ---------- 抽取 ----------

def test_extract_mixed_text():
    text = f"上 binance-vip.top 或 https://okx.com/x，转 {TRON_ADDR}，电话 +855 12 345 678，附件 notes.txt"
    ent = extract(text)
    assert "http://binance-vip.top" in ent.urls
    assert "https://okx.com/x" in ent.urls
    assert not any("notes.txt" in u for u in ent.urls)  # 文件名不算域名
    assert ("TRON", TRON_ADDR) in ent.wallets
    assert "+85512345678" in ent.phones


def test_extract_rejects_bad_tron_checksum():
    bad = TRON_ADDR[:-1] + ("u" if TRON_ADDR[-1] != "u" else "v")
    assert extract(f"地址 {bad}").wallets == []


def test_extract_email_is_not_url():
    assert extract("简历发 hr@company.com").urls == []


# ---------- 链接 ----------

@pytest.mark.parametrize("url", ["https://www.binance.com", "https://okx.com", "https://www.vietcombank.com.vn"])
def test_official_domains_are_clean(url):
    f, _ = check_url_offline(url)
    assert f.score < 25, f.reasons


@pytest.mark.parametrize("url,brand", [
    ("http://binance-vip.top", "binance"),
    ("https://binanse-support.com", "binance"),   # 拼写变形
    ("https://0kx-app.xyz", "okx"),               # 数字替换字母
    ("https://login.metamask.wallet-fix.io", "metamask"),
])
def test_impersonation_detected(url, brand):
    f, _ = check_url_offline(url)
    assert any(brand in r for r in f.reasons), f.reasons
    assert f.score >= 45


def test_short_brand_no_false_positive():
    # "gateway"、"bookx" 不应该被当成仿冒 okx / gate
    f, _ = check_url_offline("https://gateway.bookxcenter.com")
    assert not any("仿冒" in r for r in f.reasons)


def test_ip_and_apk():
    f, _ = check_url_offline("http://103.12.34.56/download/app.apk")
    assert f.score >= 25


def test_online_failure_is_graceful():
    def boom(request):
        raise httpx.ConnectError("blocked")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as c:
            return await check_url("http://okx-earn.vip", c)

    f = asyncio.run(run())
    assert f.score >= 60
    assert any("查询失败" in n for n in f.notes)


def test_new_domain_raises_score():
    def handler(request):
        return httpx.Response(200, json={"events": [{"eventAction": "registration", "eventDate": "2099-01-01T00:00:00Z"}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await check_url("https://some-shop.com", c)

    f = asyncio.run(run())
    assert any("新域名" in r for r in f.reasons)


# ---------- 电话 ----------

def test_cambodia_number_flagged():
    f = check_phone("+85512345678")
    assert f.score >= 25


def test_cn_virtual_segment():
    f = check_phone("+8617012345678")
    assert any("虚拟运营商" in r for r in f.reasons)


def test_normal_vn_number():
    f = check_phone("+84912345678")
    assert f.score == 0


# ---------- 钱包 ----------

def _tron_mock(frozen: bool, create_time_ms: int | None):
    def handler(request):
        if request.url.path.endswith("triggerconstantcontract"):
            body = json.loads(request.content)
            assert body["function_selector"] == "isBlackListed(address)"
            assert len(body["parameter"]) == 64
            return httpx.Response(200, json={"constant_result": ["0" * 63 + ("1" if frozen else "0")]})
        return httpx.Response(200, json={"create_time": create_time_ms} if create_time_ms else {})
    return httpx.MockTransport(handler)


def test_frozen_usdt_wallet():
    async def run():
        async with httpx.AsyncClient(transport=_tron_mock(True, 1_500_000_000_000)) as c:
            return await check_wallet("TRON", TRON_ADDR, c)
    f = asyncio.run(run())
    assert f.score >= 70
    assert any("冻结" in r for r in f.reasons)


def test_unfrozen_old_wallet():
    async def run():
        async with httpx.AsyncClient(transport=_tron_mock(False, 1_500_000_000_000)) as c:
            return await check_wallet("TRON", TRON_ADDR, c)
    assert asyncio.run(run()).score == 0


# ---------- 汇总与格式化 ----------

def test_analyzer_offline_sorted():
    report = asyncio.run(analyze_text("https://www.binance.com 和 http://binance-vip.top", online=False))
    assert report.findings[0].target == "http://binance-vip.top"


def test_defang():
    assert defang("http://evil.top/a") == "hxxp://evil[.]top/a"
