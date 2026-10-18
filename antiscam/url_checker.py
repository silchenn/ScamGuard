"""链接风险检测：本地启发式规则 + 域名注册时间（RDAP）+ 可选的威胁情报源。"""
from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx
import tldextract

from . import blocklist
from .config import settings
from .models import Finding

_tld = tldextract.TLDExtract(suffix_list_urls=())

# 常被仿冒的品牌 -> 官方注册域名（只写注册域，不含子域）
BRANDS: dict[str, set[str]] = {
    "binance": {"binance.com", "binance.us", "binance.info"},
    "okx": {"okx.com"},
    "huobi": {"huobi.com", "htx.com"},
    "htx": {"htx.com"},
    "coinbase": {"coinbase.com"},
    "bybit": {"bybit.com"},
    "bitget": {"bitget.com"},
    "kucoin": {"kucoin.com"},
    "metamask": {"metamask.io"},
    "trustwallet": {"trustwallet.com"},
    "tronlink": {"tronlink.org"},
    "imtoken": {"token.im", "imtoken.com"},
    "tether": {"tether.to"},
    "alipay": {"alipay.com"},
    "wechat": {"wechat.com", "qq.com"},
    "icbc": {"icbc.com.cn"},
    "paypal": {"paypal.com"},
    "vietcombank": {"vietcombank.com.vn"},
    "techcombank": {"techcombank.com", "techcombank.com.vn"},
    "momo": {"momo.vn"},
    "ababank": {"ababank.com"},  # 柬埔寨 ABA 银行
}
_BRAND_KEYS = {k.lower(): v for k, v in BRANDS.items()}

# 诈骗投资站点名称里的常见词
SCAM_WORDS = ["invest", "profit", "earn", "vip", "bonus", "airdrop", "usdt", "mining", "defi",
              "wealth", "trade", "stake", "yield", "licai", "touzi", "fanli"]

# 注册便宜、常被批量滥用的顶级域
ABUSED_TLDS = {"top", "xyz", "vip", "icu", "cc", "shop", "club", "live", "buzz", "cyou", "sbs", "cfd",
               "bond", "win", "bet", "tk", "ml", "ga", "cf", "gq", "work", "rest", "fit", "life", "asia"}

SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "cutt.ly", "t.ly", "rebrand.ly",
              "s.id", "suo.im", "dwz.cn", "shorturl.at", "rb.gy", "ow.ly"}

_LEET = str.maketrans({"0": "o", "1": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b"})


def _lev(a: str, b: str) -> int:
    if abs(len(a) - len(b)) > 2:
        return 99
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _impersonated_brand(host_labels: str, registered: str) -> str | None:
    """如果域名里出现了某个品牌名（或它的变形），但又不是该品牌的官方域名，返回品牌名。"""
    text = host_labels.lower()
    normalized = text.translate(_LEET)
    tokens = set(re.split(r"[.\-_0-9]+", text)) | set(re.split(r"[.\-_]+", normalized))
    tokens.discard("")
    for brand, official in _BRAND_KEYS.items():
        if registered in official:
            continue
        if len(brand) >= 6:
            hit = brand in text or brand in normalized or any(
                len(t) >= 5 and _lev(t, brand) == 1 for t in tokens)
        else:  # 短品牌名（okx、htx、momo）只做整词匹配，避免误报
            hit = brand in tokens
        if hit:
            return brand
    return None


def check_url_offline(url: str) -> tuple[Finding, str | None]:
    """只用本地规则检查，返回 (结果, 注册域名)。"""
    f = Finding(target=url, kind="url")
    parts = urlsplit(url if "://" in url else "http://" + url)
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        f.note("无法解析出主机名")
        return f, None

    # IP 地址直连
    try:
        ipaddress.ip_address(host)
        f.add(25, "直接用 IP 地址访问，正规平台几乎不会这样做")
        return f, None
    except ValueError:
        pass

    ex = _tld(host)
    registered = f"{ex.domain}.{ex.suffix}" if ex.suffix else host

    if registered in blocklist.get("domains") or host in blocklist.get("domains"):
        f.add(80, "域名在本地诈骗黑名单中")

    if registered in SHORTENERS:
        f.add(10, "短链接会隐藏真实地址，建议先展开再查（例如用 unshorten.it）")
        return f, registered

    if "xn--" in host:
        f.add(25, "国际化域名（Punycode），可能用形近字符冒充知名网站")

    brand = _impersonated_brand(f"{ex.subdomain}.{ex.domain}", registered)
    if brand:
        f.add(45, f"域名里含有「{brand}」，但不是它的官方域名，疑似仿冒")

    hits = [w for w in SCAM_WORDS if w in ex.domain.lower() or w in ex.subdomain.lower()]
    if hits:
        f.add(min(20, 10 * len(hits)), f"域名含有投资诱导类词汇：{', '.join(hits)}")

    if ex.suffix.split(".")[-1] in ABUSED_TLDS:
        f.add(15, f".{ex.suffix} 后缀注册便宜，常被批量用于诈骗站点")

    if ex.domain.count("-") >= 2:
        f.add(10, "域名里连字符过多")
    if ex.subdomain.count(".") >= 3:
        f.add(10, "子域名层级异常多")
    if "@" in parts.netloc:
        f.add(20, "链接中含有 @，真实跳转地址可能和你看到的不同")
    if parts.port and parts.port not in (80, 443):
        f.add(10, f"使用非标准端口 {parts.port}")
    if parts.path.lower().endswith(".apk"):
        f.add(30, "直接下载 APK 安装包，虚假投资 App 常绕开应用商店这样分发")
    if parts.scheme == "http" and "://" in url:
        f.add(5, "未使用 HTTPS 加密")

    return f, registered


async def _domain_age_days(client: httpx.AsyncClient, domain: str) -> int | None:
    r = await client.get(f"https://rdap.org/domain/{domain}", follow_redirects=True)
    if r.status_code != 200:
        return None
    for ev in r.json().get("events", []):
        if ev.get("eventAction") == "registration":
            dt = datetime.fromisoformat(ev["eventDate"].replace("Z", "+00:00"))
            return (datetime.now(timezone.utc) - dt).days
    return None


async def _safe_browsing(client: httpx.AsyncClient, url: str) -> list[str]:
    body = {
        "client": {"clientId": "antiscam-toolkit", "clientVersion": "0.1"},
        "threatInfo": {
            "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE"],
            "platformTypes": ["ANY_PLATFORM"],
            "threatEntryTypes": ["URL"],
            "threatEntries": [{"url": url}],
        },
    }
    r = await client.post(
        "https://safebrowsing.googleapis.com/v4/threatMatches:find",
        params={"key": settings.safe_browsing_key}, json=body)
    r.raise_for_status()
    return [m["threatType"] for m in r.json().get("matches", [])]


async def _urlhaus(client: httpx.AsyncClient, url: str) -> str | None:
    r = await client.post("https://urlhaus-api.abuse.ch/v1/url/", data={"url": url},
                          headers={"Auth-Key": settings.urlhaus_key})
    r.raise_for_status()
    j = r.json()
    if j.get("query_status") == "ok":
        return j.get("threat") or "listed"
    return None


async def check_url(url: str, client: httpx.AsyncClient | None = None, online: bool = True) -> Finding:
    f, registered = check_url_offline(url)
    if not online or client is None:
        return f

    if registered:
        try:
            age = await _domain_age_days(client, registered)
            if age is None:
                f.note("查不到域名注册时间（部分国家域名不支持 RDAP 查询）")
            elif age < 30:
                f.add(35, f"域名注册仅 {age} 天，新域名是诈骗站的典型特征")
            elif age < 180:
                f.add(15, f"域名注册约 {age} 天，时间较短")
            elif age > 730:
                f.add(-15, f"域名已注册 {age // 365} 年以上")
        except Exception as e:  # 网络错误不影响其他检查
            f.note(f"域名注册时间查询失败：{type(e).__name__}")

    if settings.safe_browsing_key:
        try:
            threats = await _safe_browsing(client, url)
            if threats:
                f.add(60, f"Google Safe Browsing 标记为：{', '.join(threats)}")
        except Exception as e:
            f.note(f"Safe Browsing 查询失败：{type(e).__name__}")

    if settings.urlhaus_key:
        try:
            threat = await _urlhaus(client, url)
            if threat:
                f.add(60, f"URLhaus 恶意链接库收录（{threat}）")
        except Exception as e:
            f.note(f"URLhaus 查询失败：{type(e).__name__}")

    return f
