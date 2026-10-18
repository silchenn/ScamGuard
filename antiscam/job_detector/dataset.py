"""训练数据的收集 / 标注工具：给 sample_jobs.csv 追加真实样本，并跟踪数据来源。

每一行除了 text/label，还有 source（synthetic=人工合成 / real=真实样本）和
source_note（来源说明，比如「朋友转发的招工消息」「某反诈中心通报」）。
classifier.py 训练时只用 text/label，这两列只是给人看、给统计用的，不影响模型。
"""
from __future__ import annotations

import csv
from pathlib import Path

FIELDNAMES = ["text", "label", "source", "source_note"]
REAL_SOURCE = "real"


def load_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _normalize(text: str) -> str:
    # 只做空白归一化去重；更激进的模糊匹配（比如去掉标点）容易把「同类型但不同的广告」
    # 误判成重复，反而丢真实数据，所以故意保守。
    return " ".join(text.split())


def append_sample(path: Path, text: str, label: int, source: str, source_note: str = "") -> str:
    """追加一条样本。完全相同的文本（归一化后）会被跳过，不重复写入。返回给人看的结果提示。"""
    text = text.strip()
    if not text:
        raise ValueError("文本为空")
    if label not in (0, 1):
        raise ValueError("label 必须是 0 或 1")

    rows = load_rows(path)
    existing = {_normalize(r["text"]) for r in rows}
    if _normalize(text) in existing:
        return "⚠️ 已存在完全相同的文本，跳过（没有重复写入）"

    is_new_file = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES)
        if is_new_file:
            w.writeheader()
        w.writerow({"text": text, "label": label, "source": source, "source_note": source_note})
    return "✅ 已添加"


def stats(path: Path) -> str:
    rows = load_rows(path)
    if not rows:
        return "数据集为空或文件不存在。"

    total = len(rows)
    scam = sum(1 for r in rows if r.get("label") == "1")
    legit = total - scam

    by_source: dict[str, int] = {}
    for r in rows:
        key = (r.get("source") or "unknown").strip() or "unknown"
        by_source[key] = by_source.get(key, 0) + 1

    lines = [f"共 {total} 条（诈骗 {scam} / 正常 {legit}）", "按来源："]
    for k, v in sorted(by_source.items(), key=lambda kv: -kv[1]):
        lines.append(f"  {k}: {v}")

    real = by_source.get(REAL_SOURCE, 0)
    if real == 0:
        lines.append("\n⚠️ 还没有标记为 real 的真实样本，分类器目前完全靠人工合成数据训练。"
                      "\n把候选广告文本（一条一个 .txt 文件）放进 data/job_inbox/，再跑 python cli.py job-review 标注。")
    elif real < 30:
        lines.append(f"\n真实样本还只有 {real} 条，样本量太小不足以单独评估，建议继续收集。")
    else:
        real_scam = sum(1 for r in rows if r.get("source") == REAL_SOURCE and r.get("label") == "1")
        real_legit = real - real_scam
        if real_scam == 0 or real_legit == 0:
            lines.append(f"\n真实样本已有 {real} 条，但全是同一类别（诈骗 {real_scam} / 正常 {real_legit}），"
                         "还需要收集另一类别才能评估真实数据上的效果。")
        else:
            lines.append(f"\n真实样本已有 {real} 条（诈骗 {real_scam} / 正常 {real_legit}），"
                         "重新运行 python cli.py train 会单独给出这部分数据上的评估结果。")
    return "\n".join(lines)
