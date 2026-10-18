"""电话号码风险检测（纯离线）。

注意：号码归属地只能说明「这个号码来自诈骗高发地区」，不能证明对方就是骗子。
提示语要说清楚，避免对正常的柬埔寨 / 缅甸用户造成误伤。
"""
from __future__ import annotations

import phonenumbers
from phonenumbers import PhoneNumberType, carrier, geocoder

from . import blocklist
from .models import Finding

# 东南亚诈骗园区集中的地区
HIGH_RISK_REGIONS = {"KH": "柬埔寨", "MM": "缅甸", "LA": "老挝"}
WATCH_REGIONS = {"PH": "菲律宾"}

# 中国虚拟运营商号段：实名管理相对宽松，在电信诈骗中出现较多
CN_VIRTUAL_PREFIXES = ("170", "171", "162", "165", "167")


def check_phone(e164: str) -> Finding:
    f = Finding(target=e164, kind="phone")
    try:
        num = phonenumbers.parse(e164)
    except phonenumbers.NumberParseException:
        f.note("无法解析这个号码")
        return f

    if e164 in blocklist.get("phones"):
        f.add(80, "号码在本地诈骗黑名单中")

    if not phonenumbers.is_valid_number(num):
        f.add(15, "不是有效的号码格式，可能是伪造的来电显示")
        return f

    region = phonenumbers.region_code_for_number(num)
    place = geocoder.description_for_number(num, "zh") or region
    op = carrier.name_for_number(num, "zh") or carrier.name_for_number(num, "en")
    f.note(f"归属：{place}" + (f"（{op}）" if op else ""))

    if region in HIGH_RISK_REGIONS:
        f.add(30, f"来自{HIGH_RISK_REGIONS[region]}号码。如果是陌生人主动联系、"
                  f"谈投资或招工，要高度警惕——这里是诈骗园区集中地区")
    elif region in WATCH_REGIONS:
        f.add(15, f"来自{WATCH_REGIONS[region]}号码，该地区也有较多跨境诈骗团伙")

    ntype = phonenumbers.number_type(num)
    if ntype == PhoneNumberType.VOIP:
        f.add(20, "网络电话（VoIP）号码，容易匿名批量注册")

    if region == "CN":
        national = str(num.national_number)
        if national.startswith(CN_VIRTUAL_PREFIXES):
            f.add(20, "虚拟运营商号段（170/171/162/165/167），在电信诈骗中较常见")

    if f.score == 0:
        f.note("号码本身没有明显风险特征，但请记住：骗子也会用普通号码")
    return f
