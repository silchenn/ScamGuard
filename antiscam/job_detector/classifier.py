"""机器学习部分：字符 n-gram TF-IDF + 逻辑回归。

用字符 n-gram 是因为它不需要中文分词，对中英越混杂的招聘帖也能直接用，
而且对骗子故意插空格、换同音字（「菠菜」代替「博彩」）有一定鲁棒性。
"""
from __future__ import annotations

import csv
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import Pipeline

from ..config import settings


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_csv(path: Path) -> tuple[list[str], list[int]]:
    rows = load_rows(path)
    return [r["text"] for r in rows], [int(r["label"]) for r in rows]


def build_pipeline() -> Pipeline:
    return Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(1, 3), min_df=1, sublinear_tf=True)),
        ("clf", LogisticRegression(max_iter=2000, class_weight="balanced", C=2.0)),
    ])


def train(data_path: Path, model_path: Path | None = None) -> str:
    """训练并保存模型，返回 5 折交叉验证报告。

    交叉验证的预测值是「模型没见过这一行」时做出的判断（out-of-fold），
    所以可以放心地只挑真实样本（source=real）那部分出来单独看效果，
    不会被合成数据的高准确率掩盖——这是专门用来回答
    「这到底是不是在真实数据上训出来的」这个问题的。
    """
    model_path = model_path or settings.job_model_path
    rows = load_rows(data_path)
    texts = [r["text"] for r in rows]
    labels = [int(r["label"]) for r in rows]
    sources = [(r.get("source") or "unknown").strip() or "unknown" for r in rows]

    pipe = build_pipeline()
    folds = min(5, min(labels.count(0), labels.count(1)))
    preds = cross_val_predict(pipe, texts, labels, cv=StratifiedKFold(folds, shuffle=True, random_state=0))
    report = classification_report(labels, preds, target_names=["正常招聘", "诈骗招聘"], digits=3)

    report += _real_data_breakdown(labels, preds, sources)

    pipe.fit(texts, labels)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipe, model_path)
    return report


def _real_data_breakdown(labels: list[int], preds, sources: list[str]) -> str:
    real_idx = [i for i, s in enumerate(sources) if s == "real"]
    if not real_idx:
        return ("\n\n目前数据集里还没有标记为 real 的真实样本，以上全部是在人工合成数据上的结果，"
                "真实场景效果大概率更差。用 python cli.py job-review 标注真实样本后再重新训练。")
    real_labels = [labels[i] for i in real_idx]
    real_preds = [preds[i] for i in real_idx]
    if len(set(real_labels)) < 2:
        return (f"\n\n真实样本目前有 {len(real_idx)} 条，但全是同一类别，"
                "还不足以单独评估，继续收集另一类别的真实样本。")
    real_report = classification_report(real_labels, real_preds,
                                         target_names=["正常招聘", "诈骗招聘"], digits=3, zero_division=0)
    return f"\n\n—— 仅看 {len(real_idx)} 条真实样本（out-of-fold 预测，模型训练时没见过它们）——\n{real_report}"


_model = None


def predict_proba(text: str) -> float | None:
    """返回「是诈骗招聘」的概率；没有训练好的模型时返回 None。"""
    global _model
    if _model is None:
        if not settings.job_model_path.exists():
            return None
        _model = joblib.load(settings.job_model_path)
    return float(_model.predict_proba([text])[0][1])
