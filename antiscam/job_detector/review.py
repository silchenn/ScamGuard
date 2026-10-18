"""交互式标注：把 data/job_inbox/ 里一条条候选招聘广告文本标成诈骗/正常，追加进训练集。

候选文本自己判断真伪，规则分和模型概率只是参考，不代表标注结论——
这正是「人工审核」而不是自动吸收用户/网络内容的地方，呼应 README 里举报不自动拉黑的原则。
"""
from __future__ import annotations

from pathlib import Path

from .classifier import predict_proba
from .dataset import REAL_SOURCE, append_sample
from .rules import score_rules

PREVIEW_CHARS = 500


def run_review(inbox: Path, data_path: Path) -> None:
    inbox.mkdir(parents=True, exist_ok=True)
    reviewed_dir = inbox / "reviewed"
    files = sorted(p for p in inbox.glob("*.txt") if p.is_file())

    if not files:
        print(f"{inbox} 里没有待标注的 .txt 文件。\n"
              "把候选招聘广告文本放进去，一条广告一个文件（文件名随意，比如 news_2024-05.txt），"
              "然后重新运行这个命令。")
        return

    print(f"共 {len(files)} 条待标注。规则分 / 模型概率只是参考，最终判断由你来定。")
    for path in files:
        text = path.read_text(encoding="utf-8").strip()
        if not text:
            print(f"[{path.name}] 内容为空，跳过。")
            continue

        f = score_rules(text)
        p = predict_proba(text)
        hint = f"规则分 {f.score}" + (f"，模型诈骗概率 {p:.0%}" if p is not None else "（无训练好的模型）")
        preview = text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + "……"
        print("\n" + "=" * 60)
        print(f"[{path.name}] 参考：{hint}")
        print(preview)

        choice = input("这是诈骗招聘吗？[s]是  [l]不是/正常  [k]跳过  [q]退出：").strip().lower()
        if choice == "q":
            print("已退出。跳过和没处理的文件原样留在 inbox 里，下次还能继续标注。")
            return
        if choice in ("", "k"):
            continue
        if choice not in ("s", "l"):
            print("没看懂这个输入，跳过这一条（文件保留，之后可以重跑）。")
            continue

        label = 1 if choice == "s" else 0
        default_note = f"人工标注，候选文件 {path.name}"
        note = input(f"来源说明（直接回车用默认值「{default_note}」）：").strip() or default_note

        msg = append_sample(data_path, text, label, source=REAL_SOURCE, source_note=note)
        print(msg)

        reviewed_dir.mkdir(exist_ok=True)
        path.rename(reviewed_dir / path.name)

    print("\n全部处理完毕。运行 python cli.py job-stats 看看数据集现状，再用 python cli.py train 重新训练。")
