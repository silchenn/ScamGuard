"""虚假招聘识别：规则打分为主，机器学习模型为辅。"""
from __future__ import annotations

import re

from ..models import Finding
from .classifier import predict_proba
from .rules import score_rules

# 判断一段文字是不是「招聘信息」，决定机器人要不要跑招聘检测
_JOB_HINT = re.compile(r"招聘|招人|急招|岗位|职位|月薪|薪资|工资|待遇|hiring|recruit|salary|job|tuyển|lương|việc\s*làm", re.I)


def looks_like_job_ad(text: str) -> bool:
    return len(text) >= 30 and len(_JOB_HINT.findall(text)) >= 1


def check_job(text: str) -> Finding:
    f = score_rules(text)
    p = predict_proba(text)
    if p is not None:
        rule_score = f.score
        blended = round(0.65 * rule_score + 0.35 * p * 100)
        f.score = max(0, min(100, blended))
        f.note(f"规则得分 {rule_score}，模型判断为诈骗招聘的概率 {p:.0%}，综合 {f.score}")
    else:
        f.note("未找到训练好的模型，仅使用规则打分（运行 python cli.py train 训练模型）")
    return f


__all__ = ["check_job", "looks_like_job_ad", "score_rules"]
