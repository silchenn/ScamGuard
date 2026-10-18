from antiscam.job_detector.classifier import load_csv, load_rows, train
from antiscam.job_detector.dataset import append_sample, stats
from antiscam.job_detector.review import run_review


def _seed(path, rows):
    import csv
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["text", "label", "source", "source_note"])
        w.writeheader()
        w.writerows(rows)


# ---------- append_sample ----------

def test_append_sample_creates_file_with_header(tmp_path):
    path = tmp_path / "jobs.csv"
    msg = append_sample(path, "招聘客服，到了再签合同", 1, source="real", source_note="测试")
    assert "已添加" in msg
    rows = load_rows(path)
    assert len(rows) == 1
    assert rows[0]["label"] == "1"
    assert rows[0]["source"] == "real"


def test_append_sample_dedupes_identical_text(tmp_path):
    path = tmp_path / "jobs.csv"
    append_sample(path, "同一条广告", 1, source="real")
    msg = append_sample(path, "同一条广告", 1, source="real")
    assert "已存在" in msg
    assert len(load_rows(path)) == 1


def test_append_sample_dedupes_after_whitespace_normalization(tmp_path):
    path = tmp_path / "jobs.csv"
    append_sample(path, "广告   文字", 1, source="real")
    msg = append_sample(path, "广告 文字", 1, source="real")
    assert "已存在" in msg


def test_append_sample_rejects_empty_text(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        append_sample(tmp_path / "jobs.csv", "   ", 1, source="real")


def test_existing_classifier_load_csv_unaffected_by_new_columns(tmp_path):
    path = tmp_path / "jobs.csv"
    append_sample(path, "正常招聘广告", 0, source="synthetic", source_note="x")
    append_sample(path, "诈骗招聘广告", 1, source="real", source_note="y")
    texts, labels = load_csv(path)
    assert texts == ["正常招聘广告", "诈骗招聘广告"]
    assert labels == [0, 1]


# ---------- stats ----------

def test_stats_empty_dataset(tmp_path):
    assert "空" in stats(tmp_path / "missing.csv")


def test_stats_reports_no_real_samples(tmp_path):
    path = tmp_path / "jobs.csv"
    _seed(path, [{"text": "a", "label": "1", "source": "synthetic", "source_note": ""}])
    out = stats(path)
    assert "还没有标记为 real" in out


def test_stats_reports_real_breakdown_when_both_labels_present(tmp_path):
    path = tmp_path / "jobs.csv"
    rows = [{"text": f"scam{i}", "label": "1", "source": "real", "source_note": ""} for i in range(20)]
    rows += [{"text": f"legit{i}", "label": "0", "source": "real", "source_note": ""} for i in range(20)]
    _seed(path, rows)
    out = stats(path)
    assert "重新运行 python cli.py train" in out


# ---------- train() 真实样本分段报告 ----------

def test_train_reports_no_real_data_by_default(tmp_path):
    path = tmp_path / "jobs.csv"
    rows = ([{"text": f"诈骗 月薪2万 护照统一保管 到了再签合同 招聘{i}", "label": "1",
              "source": "synthetic", "source_note": ""} for i in range(6)]
            + [{"text": f"正规公司招聘翻译 签订劳动合同 办理工作签证 第{i}号", "label": "0",
                "source": "synthetic", "source_note": ""} for i in range(6)])
    _seed(path, rows)
    report = train(path, model_path=tmp_path / "model.joblib")
    assert "还没有标记为 real 的真实样本" in report


def test_train_breaks_down_real_samples_when_present(tmp_path):
    path = tmp_path / "jobs.csv"
    synth = ([{"text": f"诈骗 月薪2万 护照统一保管 到了再签合同 招聘{i}", "label": "1",
               "source": "synthetic", "source_note": ""} for i in range(6)]
             + [{"text": f"正规公司招聘翻译 签订劳动合同 办理工作签证 第{i}号", "label": "0",
                 "source": "synthetic", "source_note": ""} for i in range(6)])
    real = ([{"text": f"真实诈骗样本招工信息{i}", "label": "1", "source": "real", "source_note": ""}
             for i in range(3)]
            + [{"text": f"真实正常招聘信息{i}", "label": "0", "source": "real", "source_note": ""}
               for i in range(3)])
    _seed(path, synth + real)
    report = train(path, model_path=tmp_path / "model.joblib")
    assert "仅看 6 条真实样本" in report


# ---------- run_review（模拟交互输入） ----------

def test_run_review_labels_and_moves_files(tmp_path, monkeypatch):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "a.txt").write_text("招聘客服 月薪2万 护照统一保管 到了再签合同", encoding="utf-8")
    (inbox / "b.txt").write_text("正规公司招聘翻译 签订劳动合同", encoding="utf-8")

    answers = iter(["s", "", "l", ""])  # a: 诈骗+默认备注；b: 正常+默认备注
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    data_path = tmp_path / "jobs.csv"
    run_review(inbox, data_path)

    rows = load_rows(data_path)
    assert len(rows) == 2
    assert {r["label"] for r in rows} == {"0", "1"}
    assert all(r["source"] == "real" for r in rows)
    assert (inbox / "reviewed" / "a.txt").exists()
    assert (inbox / "reviewed" / "b.txt").exists()
    assert not (inbox / "a.txt").exists()


def test_run_review_quit_leaves_remaining_files(tmp_path, monkeypatch):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "a.txt").write_text("第一条", encoding="utf-8")
    (inbox / "b.txt").write_text("第二条", encoding="utf-8")

    answers = iter(["q"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    data_path = tmp_path / "jobs.csv"
    run_review(inbox, data_path)

    assert (inbox / "a.txt").exists()
    assert (inbox / "b.txt").exists()
    assert not data_path.exists()  # 第一条就退出，还没写过任何东西


def test_run_review_empty_inbox_prints_instructions(tmp_path, capsys):
    inbox = tmp_path / "inbox"
    run_review(inbox, tmp_path / "jobs.csv")
    out = capsys.readouterr().out
    assert "没有待标注" in out
    assert inbox.exists()  # 应该自动创建目录
