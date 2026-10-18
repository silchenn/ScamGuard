"""命令行入口：不用 Telegram 也能测试检测效果。

  python cli.py check "可疑内容……"          # 检测任意文本里的链接 / 电话 / 钱包 / 招聘信息
  python cli.py check --offline "……"        # 不联网，只用本地规则
  python cli.py job ad.txt                   # 把文件当招聘广告检测（- 表示从标准输入读）
  python cli.py train                        # 用 data/sample_jobs.csv 训练招聘分类模型
  python cli.py job-add ad.txt --label scam --source-note "朋友转发的招工消息"
  python cli.py job-review                   # 交互式标注 data/job_inbox/ 里的候选广告
  python cli.py job-stats                    # 查看训练数据集按类别/来源的统计
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from antiscam.analyzer import analyze_text
from antiscam.config import DATA_DIR
from antiscam.formatter import format_report


def main() -> None:
    p = argparse.ArgumentParser(description="东南亚诈骗防御工具包")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="检测一段文本")
    c.add_argument("text", nargs="+")
    c.add_argument("--offline", action="store_true", help="不进行任何联网查询")

    j = sub.add_parser("job", help="检测招聘广告（文件路径，或 - 读取标准输入）")
    j.add_argument("file")
    j.add_argument("--offline", action="store_true")

    t = sub.add_parser("train", help="训练招聘分类模型")
    t.add_argument("--data", default=str(DATA_DIR / "sample_jobs.csv"))

    a = sub.add_parser("job-add", help="给训练集添加一条真实招聘广告样本（文件路径，或 - 读取标准输入）")
    a.add_argument("file")
    a.add_argument("--label", choices=["scam", "legit"], required=True, help="scam=诈骗招聘，legit=正常招聘")
    a.add_argument("--source-note", default="", help="来源说明，例如「朋友转发的招工消息」「某反诈中心通报」")
    a.add_argument("--data", default=str(DATA_DIR / "sample_jobs.csv"))

    r = sub.add_parser("job-review", help="交互式标注 data/job_inbox/ 里的候选招聘广告")
    r.add_argument("--inbox", default=str(DATA_DIR / "job_inbox"))
    r.add_argument("--data", default=str(DATA_DIR / "sample_jobs.csv"))

    s = sub.add_parser("job-stats", help="查看训练数据集按类别/来源的统计")
    s.add_argument("--data", default=str(DATA_DIR / "sample_jobs.csv"))

    args = p.parse_args()

    if args.cmd == "train":
        from antiscam.job_detector.classifier import train
        print(train(Path(args.data)))
        print("模型已保存。")
        return

    if args.cmd == "job-add":
        from antiscam.job_detector.dataset import append_sample
        text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        label = 1 if args.label == "scam" else 0
        print(append_sample(Path(args.data), text, label, source="real", source_note=args.source_note))
        return

    if args.cmd == "job-review":
        from antiscam.job_detector.review import run_review
        run_review(Path(args.inbox), Path(args.data))
        return

    if args.cmd == "job-stats":
        from antiscam.job_detector.dataset import stats
        print(stats(Path(args.data)))
        return

    if args.cmd == "check":
        text, force_job = " ".join(args.text), False
    else:
        text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        force_job = True

    report = asyncio.run(analyze_text(text, online=not args.offline, force_job=force_job))
    print(format_report(report))


if __name__ == "__main__":
    main()
