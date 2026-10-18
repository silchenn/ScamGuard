"""虚假高薪招聘的「红旗」规则（中文 / 英文 / 越南语）。

每条规则：(正则, 分数, 中文理由)。同一类信号只计一次分，避免一则广告重复堆砌关键词刷高分。
规则来自公开报道中东南亚诈骗园区的招募特征，可以按需要增删。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..models import Finding


@dataclass(frozen=True)
class Rule:
    category: str
    pattern: re.Pattern
    points: int
    reason: str


def _r(category: str, pattern: str, points: int, reason: str) -> Rule:
    return Rule(category, re.compile(pattern, re.I), points, reason)


RULES: list[Rule] = [
    # 工作地点：诈骗园区集中地
    _r("location", r"柬埔寨|西港|西哈努克|金边|波贝|巴域|缅甸|妙瓦底|kk园区|电诈园|金三角|老挝|迪拜园区|菲律宾园区"
                   r"|cambodia|sihanoukville|phnom\s*penh|myanmar|myawaddy|golden\s*triangle|\blaos\b"
                   r"|campuchia|căm\s*pu\s*chia|miến\s*điện|xi\s*hanuk", 20,
       "工作地点在东南亚诈骗园区集中地区"),
    _r("location_vague", r"东南亚|海外高薪|出国务工|境外工作|overseas\s+job|work\s+abroad|việc\s*làm\s*nước\s*ngoài", 10,
       "只笼统写「东南亚 / 海外」，不说具体城市和公司"),

    # 门槛低
    _r("no_exp", r"无需经验|不需要经验|不要经验|零基础|小白|新手可做|新手也可|有人带|手把手|不限学历|不看学历|会打字|会用手机|会聊天"
                 r"|no\s+experience|no\s+skills?\s+(?:needed|required)|không\s*cần\s*kinh\s*nghiệm", 15,
       "声称无需经验、不限学历"),

    # 出行全包
    _r("travel", r"包机票|报销机票|机票报销|包路费|落地签|代办签证|包吃包住|包食宿|接机"
                 r"|(?:负责|承担|提供|报销)[^，。]{0,4}(?:机票|路费|签证)"
                 r"|free\s+(?:flight|ticket|visa|accommodation)|visa\s+provided"
                 r"|bao\s*vé\s*máy\s*bay|bao\s*ăn\s*ở|lo\s*visa", 15,
       "承诺包机票、包签证、包吃住，用来降低你出境的心理门槛"),

    # 只用即时通讯联系
    _r("im_only", r"纸飞机|飞机号|\btg[:：\s]|telegram|电报|whatsapp|私信|加微|(?<![\w.])@\w{4,}|liên\s*hệ\s*(?:qua\s*)?(?:tele|zalo)", 15,
       "只给 Telegram / WhatsApp 等私聊方式，没有公司座机或邮箱"),

    # 职位描述模糊、带有诈骗行话
    _r("vague_role", r"打字员|聊天员|网络推广|网销|客服专员|跑单|跑分|资金盘|菠菜|博彩|彩票推广|商务专员"
                     r"|typing\s+job|chat\s+(?:agent|operator)|customer\s+service.*(?:online|crypto)"
                     r"|nhân\s*viên\s*đánh\s*máy|chăm\s*sóc\s*khách\s*hàng\s*online", 15,
       "岗位是「打字员 / 聊天客服 / 网络推广」等，这正是园区里诈骗话务员的伪装说法"),

    # 高薪 + 日结 + 保底
    _r("easy_money", r"日结|周结|保底|轻松月入|躺赚|高提成|上不封顶|income\s+guaranteed|easy\s+money|thu\s*nhập\s*khủng", 10,
       "强调「日结、保底、上不封顶」等轻松赚钱话术"),

    # 合同与证件
    _r("contract", r"不签合同|无合同|(?:到了|到岗|到达|抵达|落地)(?:后|以后)?(?:再)?签(?:订|署)?(?:劳动)?合同|到了再签|先出境|护照(?:交|统一保管|上交)|无需护照|走小路|偷渡|不走正规"
                   r"|no\s+contract|passport\s+(?:kept|held)|hộ\s*chiếu.*giữ", 25,
       "提到「到了再签合同」「护照统一保管」或非正规出境——这是人口贩卖的强烈信号"),

    # 急招
    _r("urgent", r"急招|名额有限|今天就能走|马上出发|立即出发|hurry|limited\s+slots|tuyển\s*gấp", 5,
       "制造紧迫感，催你尽快动身"),

    # 年龄、外貌等奇怪要求（常见于针对年轻人的招募）
    _r("age", r"18[-~至到]2[5-9]岁|形象好|年轻优先|单身优先", 5, "对年龄、外貌、婚姻状况有与岗位无关的要求"),
]

# 「高薪」单独处理：把薪资换算成人民币月薪
_SALARY_RE = re.compile(
    r"(?:月薪|月入|工资|底薪|薪资|薪水|待遇|收入|lương|salary)[^\d]{0,8}"
    r"(\d+(?:\.\d+)?)\s*(万|w|k|千|triệu|tr|usd|美金|美元|\$)?", re.I)
_DOLLAR_RE = re.compile(r"\$\s?(\d[\d,]*)|(\d[\d,]*)\s*(?:usd|美金|美元)", re.I)


def _monthly_cny(text: str) -> float | None:
    best = None
    for m in _SALARY_RE.finditer(text):
        val, unit = float(m.group(1)), (m.group(2) or "").lower()
        if unit in ("万", "w"):
            val *= 10_000
        elif unit in ("k", "千"):
            val *= 1_000
        elif unit in ("triệu", "tr"):
            val *= 1_000_000 * 0.00029  # 越南盾 -> 人民币（粗略）
        elif unit in ("usd", "美金", "美元", "$"):
            val *= 7.1
        best = max(best or 0, val)
    for m in _DOLLAR_RE.finditer(text):
        val = float((m.group(1) or m.group(2)).replace(",", "")) * 7.1
        if val < 200_000:  # 排除明显不是月薪的数字
            best = max(best or 0, val)
    return best


def score_rules(text: str) -> Finding:
    f = Finding(target=text[:60] + ("…" if len(text) > 60 else ""), kind="job")
    hit_categories = set()
    for rule in RULES:
        if rule.category in hit_categories:
            continue
        if rule.pattern.search(text):
            hit_categories.add(rule.category)
            f.add(rule.points, rule.reason)

    # 高薪本身不可疑（技术岗、外派岗本来就贵），可疑的是「高薪 + 零门槛 / 模糊岗位」
    salary = _monthly_cny(text)
    if salary and salary >= 15_000 and hit_categories & {"no_exp", "vague_role"}:
        f.add(20, f"薪资约合人民币 {salary:,.0f}/月，却几乎不要求任何技能——天上不会掉馅饼")
    elif salary and salary >= 30_000:
        f.add(10, f"薪资约合人民币 {salary:,.0f}/月，明显偏高，请核实公司和岗位真实性")

    # 组合信号：园区地点 + 包机票 + 只用私聊，几乎就是标准模板
    if {"location", "travel", "im_only"} <= hit_categories:
        f.add(10, "同时出现「园区地点 + 包机票 + 只能私聊」，符合诈骗园区招募的典型模板")

    if not re.search(r"有限公司|股份|集团|co\.?,?\s*ltd|inc\.|corporation|công\s*ty", text, re.I):
        f.add(5, "没有写明具体公司名称")
    return f
