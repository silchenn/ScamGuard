"""把报告格式化成适合在聊天窗口阅读的纯文本。"""
from __future__ import annotations

import re

from .models import Finding, Report

ICON = {"high": "🔴", "medium": "🟡", "low": "🟢"}
KIND_ZH = {"url": "链接", "phone": "电话", "wallet": "钱包地址", "job": "招聘信息"}

HELP_FOOTER = (
    "\n—\n结果仅供参考，「未发现明显风险」不等于安全。\n"
    "已经转账？立刻停止继续付款，保留聊天记录和转账凭证并报警。\n"
    "中国：拨打 110 或国家反诈专线 96110；越南：拨打 113；其他地区请联系当地警方。"
)


def defang(s: str) -> str:
    """把链接改写成不可点击的形式，防止用户在结果里误点诈骗网址。"""
    s = re.sub(r"^http", "hxxp", s, flags=re.I)
    return s.replace(".", "[.]") if "://" in s or "." in s else s


def format_finding(f: Finding) -> str:
    target = defang(f.target) if f.kind == "url" else f.target
    lines = [f"{ICON[f.level]} {KIND_ZH[f.kind]}：{target}", f"   结论：{f.level_zh}（风险分 {f.score}/100）"]
    for r in f.reasons:
        lines.append(f"   • {r}")
    for n in f.notes:
        lines.append(f"   ℹ️ {n}")
    return "\n".join(lines)


def format_report(report: Report) -> str:
    if report.empty:
        return ("没有在消息里找到链接、电话号码、钱包地址或招聘信息。\n"
                "你可以直接粘贴可疑的网址、号码、USDT 地址，或者整段招聘广告。")
    body = "\n\n".join(format_finding(f) for f in report.findings)
    return body + HELP_FOOTER
