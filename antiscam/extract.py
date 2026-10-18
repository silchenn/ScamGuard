"""从一段自由文本中抽取链接、电话号码和加密货币钱包地址。"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import phonenumbers
import tldextract

# 离线使用内置的公共后缀列表快照，避免运行时联网下载
_tld = tldextract.TLDExtract(suffix_list_urls=())

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"

URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"'，。！？、）)】]+", re.I)
# 不带协议的裸域名，例如 binance-vip.top；之后再用公共后缀列表过滤掉 file.txt 之类的误报
BARE_DOMAIN_RE = re.compile(
    r"(?<![@\w.-])((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:[a-z]{2,24}|xn--[a-z0-9-]+))(/[^\s，。]*)?",
    re.I,
)
TRON_RE = re.compile(r"\bT[1-9A-HJ-NP-Za-km-z]{33}\b")
ETH_RE = re.compile(r"\b0x[a-fA-F0-9]{40}\b")
BTC_RE = re.compile(r"\b(?:bc1[ac-hj-np-z02-9]{25,59}|[13][1-9A-HJ-NP-Za-km-z]{25,34})\b")

# 这些后缀看起来像域名但通常是文件名
_FILE_EXTS = {"txt", "jpg", "jpeg", "png", "gif", "pdf", "doc", "docx", "xls", "xlsx", "zip", "rar", "mp4", "py", "js"}


def b58decode_check(s: str) -> bytes | None:
    """Base58Check 解码；校验和不对时返回 None。TRON 和比特币传统地址都用这个格式。"""
    num = 0
    for ch in s:
        idx = _B58.find(ch)
        if idx < 0:
            return None
        num = num * 58 + idx
    raw = num.to_bytes((num.bit_length() + 7) // 8, "big")
    raw = b"\x00" * (len(s) - len(s.lstrip("1"))) + raw
    if len(raw) < 5:
        return None
    payload, checksum = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4] != checksum:
        return None
    return payload


@dataclass
class Entities:
    urls: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)  # E.164 格式
    wallets: list[tuple[str, str]] = field(default_factory=list)  # (chain, address)

    @property
    def empty(self) -> bool:
        return not (self.urls or self.phones or self.wallets)


def _dedupe(items):
    seen, out = set(), []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out


def extract(text: str, default_region: str = "CN") -> Entities:
    ent = Entities()

    # 1. 钱包地址（先抽，后面从文本里抹掉，避免被误识别成域名或号码）
    for m in TRON_RE.finditer(text):
        p = b58decode_check(m.group())
        if p and len(p) == 21 and p[0] == 0x41:
            ent.wallets.append(("TRON", m.group()))
    for m in ETH_RE.finditer(text):
        ent.wallets.append(("ETH", m.group()))
    for m in BTC_RE.finditer(text):
        addr = m.group()
        if addr.startswith("bc1") or b58decode_check(addr):
            ent.wallets.append(("BTC", addr))
    scrubbed = text
    for _, addr in ent.wallets:
        scrubbed = scrubbed.replace(addr, " ")

    # 2. 链接
    spans = []
    for m in URL_RE.finditer(scrubbed):
        url = m.group().rstrip(".,;:!?")
        if url.lower().startswith("www."):
            url = "http://" + url
        ent.urls.append(url)
        spans.append(m.span())
    for m in BARE_DOMAIN_RE.finditer(scrubbed):
        if any(a <= m.start() < b for a, b in spans):
            continue
        host = m.group(1).lower()
        ex = _tld(host)
        if not ex.suffix or not ex.domain or ex.suffix in _FILE_EXTS:
            continue
        ent.urls.append("http://" + host + (m.group(2) or ""))

    # 3. 电话号码
    for match in phonenumbers.PhoneNumberMatcher(scrubbed, default_region):
        ent.phones.append(phonenumbers.format_number(match.number, phonenumbers.PhoneNumberFormat.E164))

    ent.urls = _dedupe(ent.urls)
    ent.phones = _dedupe(ent.phones)
    ent.wallets = _dedupe(ent.wallets)
    return ent
