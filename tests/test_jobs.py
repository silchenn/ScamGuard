from antiscam.config import DATA_DIR
from antiscam.job_detector import looks_like_job_ad
from antiscam.job_detector.classifier import load_csv
from antiscam.job_detector.rules import _monthly_cny, score_rules

# 不在训练数据里的样本，用来检查规则的泛化能力
UNSEEN_SCAM = [
    "诚聘海外直播运营，地点：柬埔寨金边，待遇优厚月入2.2万起，新手可做有人带，公司负责机票和签证，"
    "到岗后再签订合同，感兴趣的朋友加飞机号 @pp_media01 详聊",
    "Remote-to-onsite chat support role in Phnom Penh, $2,800 per month, no experience, "
    "we pay your flight, passport held by HR, telegram @hr_kh",
]
UNSEEN_LEGIT = [
    "胡志明市某某贸易有限公司招聘中文翻译，要求HSK6级，2年以上经验，月薪2000-2500美元，"
    "签订正式劳动合同，公司办理工作许可，面试地址第一郡",
    "某某电力建设集团有限公司招聘柬埔寨水电站项目电气工程师，注册电气工程师证书，5年经验，"
    "国内签订劳动合同，公司办理工作签证，集团官网投递",
]


def test_salary_parsing():
    assert _monthly_cny("月薪2万起") == 20_000
    assert _monthly_cny("月薪25k") == 25_000
    assert round(_monthly_cny("salary $3,000/month")) == 21_300
    assert _monthly_cny("lương 40 triệu") > 10_000


def test_unseen_scam_ads_high():
    for ad in UNSEEN_SCAM:
        f = score_rules(ad)
        assert f.score >= 60, (ad, f.reasons)


def test_unseen_legit_ads_low():
    for ad in UNSEEN_LEGIT:
        f = score_rules(ad)
        assert f.score < 25, (ad, f.reasons)


def test_rules_separate_sample_dataset():
    texts, labels = load_csv(DATA_DIR / "sample_jobs.csv")
    scam = [score_rules(t).score for t, y in zip(texts, labels) if y == 1]
    legit = [score_rules(t).score for t, y in zip(texts, labels) if y == 0]
    # 每条诈骗样本至少「可疑」，每条正常样本都不到「高风险」
    assert min(scam) >= 25, sorted(scam)[:5]
    assert max(legit) < 60, sorted(legit)[-5:]


def test_job_ad_detection():
    assert looks_like_job_ad(UNSEEN_SCAM[0])
    assert not looks_like_job_ad("晚上一起吃饭吗")
