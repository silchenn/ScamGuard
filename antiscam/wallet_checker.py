"""加密货币钱包地址检测。重点是波场（TRON）上的 USDT——东南亚诈骗收款最常用的方式。"""
from __future__ import annotations

from datetime import datetime, timezone

import httpx

from . import blocklist
from .config import settings
from .extract import b58decode_check
from .models import Finding

USDT_TRC20 = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
TRONGRID = "https://api.trongrid.io"

EXPLORERS = {
    "TRON": "https://tronscan.org/#/address/{}",
    "ETH": "https://etherscan.io/address/{}",
    "BTC": "https://mempool.space/address/{}",
}


def _tron_hex20(addr: str) -> str:
    payload = b58decode_check(addr)
    assert payload and len(payload) == 21
    return payload[1:].hex()


async def _tron_account_age_days(client: httpx.AsyncClient, addr: str) -> int | None:
    r = await client.post(f"{TRONGRID}/wallet/getaccount", json={"address": addr, "visible": True},
                          headers=_tron_headers())
    r.raise_for_status()
    ct = r.json().get("create_time")
    if not ct:
        return None  # 从未激活的地址
    created = datetime.fromtimestamp(ct / 1000, tz=timezone.utc)
    return (datetime.now(timezone.utc) - created).days


async def _usdt_frozen(client: httpx.AsyncClient, addr: str) -> bool:
    """调用 USDT 合约的 isBlackListed(address)：被 Tether 冻结的地址通常涉及诈骗或洗钱。"""
    body = {
        "owner_address": addr,
        "contract_address": USDT_TRC20,
        "function_selector": "isBlackListed(address)",
        "parameter": _tron_hex20(addr).rjust(64, "0"),
        "visible": True,
    }
    r = await client.post(f"{TRONGRID}/wallet/triggerconstantcontract", json=body, headers=_tron_headers())
    r.raise_for_status()
    result = r.json().get("constant_result") or ["0"]
    return int(result[0] or "0", 16) == 1


def _tron_headers() -> dict[str, str]:
    return {"TRON-PRO-API-KEY": settings.trongrid_key} if settings.trongrid_key else {}


async def check_wallet(chain: str, addr: str, client: httpx.AsyncClient | None = None,
                       online: bool = True) -> Finding:
    f = Finding(target=addr, kind="wallet")
    f.note(f"链：{chain}　浏览器：{EXPLORERS[chain].format(addr)}")
    f.note(f"举报记录：https://www.chainabuse.com/address/{addr}")

    if addr in blocklist.get("wallets"):
        f.add(80, "地址在本地诈骗黑名单中")

    if chain == "TRON" and online and client is not None:
        try:
            if await _usdt_frozen(client, addr):
                f.add(70, "该地址已被 Tether 冻结 USDT，通常意味着涉及诈骗或洗钱")
        except Exception as e:
            f.note(f"USDT 冻结状态查询失败：{type(e).__name__}")
        try:
            age = await _tron_account_age_days(client, addr)
            if age is None:
                f.add(10, "这是一个从未激活过的新地址")
            elif age < 7:
                f.add(20, f"地址仅创建 {age} 天，诈骗团伙会频繁更换收款地址")
        except Exception as e:
            f.note(f"地址创建时间查询失败：{type(e).__name__}")

    f.note("记住：要求你转 USDT 来「解冻账户」「缴税」「付提现手续费」的，全部是诈骗")
    return f
