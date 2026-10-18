"""检测结果的数据结构。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Finding:
    """针对单个目标（链接 / 电话 / 钱包 / 招聘文本）的检测结果。

    score 为 0–100 的风险分；reasons 是加减分的理由；notes 是不影响分数的提示
    （例如某个在线查询失败、建议去哪里进一步核实）。
    """

    target: str
    kind: str  # "url" | "phone" | "wallet" | "job"
    score: int = 0
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def add(self, points: int, reason: str) -> None:
        self.score = max(0, min(100, self.score + points))
        sign = "+" if points >= 0 else ""
        self.reasons.append(f"[{sign}{points}] {reason}")

    def note(self, text: str) -> None:
        self.notes.append(text)

    @property
    def level(self) -> str:
        if self.score >= 60:
            return "high"
        if self.score >= 25:
            return "medium"
        return "low"

    @property
    def level_zh(self) -> str:
        return {"high": "高风险", "medium": "可疑", "low": "未发现明显风险"}[self.level]


@dataclass
class Report:
    """一次查询（一段用户输入）的完整报告。"""

    findings: list[Finding] = field(default_factory=list)

    @property
    def max_score(self) -> int:
        return max((f.score for f in self.findings), default=0)

    @property
    def empty(self) -> bool:
        return not self.findings
