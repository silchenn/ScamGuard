# 东南亚诈骗防御工具包 · antiscam-toolkit

两个入门级反诈项目，共用同一套检测核心：

1. **防骗查询机器人**（Telegram）：把可疑的链接、电话号码或 USDT 地址发给机器人，它会返回风险评估。
2. **虚假高薪招聘识别器**：识别「柬埔寨 / 缅甸高薪客服、包机票」这类诈骗园区招募广告。可以单独用命令行跑，机器人也会自动检测。

```
用户消息 ──► extract.py 抽取实体 ──┬─► url_checker     启发式规则 + 域名年龄(RDAP) + Safe Browsing / URLhaus
                                  ├─► phone_checker   归属地、号段、VoIP
                                  ├─► wallet_checker  TRON 校验 + USDT 冻结状态 + 地址创建时间
                                  └─► job_detector    三语红旗规则 + TF-IDF 分类器
                                             │
                               analyzer.py 汇总 ──► formatter.py ──► bot.py / cli.py
```

## 快速开始

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python cli.py train                                     # 训练招聘分类模型（已附带训练好的模型，可跳过）
python cli.py check "上 binance-vip.top 入金，客服 +855 12 345 678"
python cli.py job ad.txt                                # 检测一则招聘广告
python -m pytest -q                                     # 跑测试
```

### 启动机器人

1. 在 Telegram 里找 **@BotFather**，发送 `/newbot`，拿到 token。
2. `cp .env.example .env`，把 token 填进 `TELEGRAM_BOT_TOKEN`。
3. 运行 `python bot.py`，然后在 Telegram 里给你的机器人发消息。

机器人命令：直接发文字就会自动检测；`/job <广告>` 强制按招聘检测；`/report <目标> <说明>` 提交举报。

### 启动网页版

```bash
uvicorn web.app:app --reload --port 8000
```

打开浏览器访问 http://localhost:8000 ，粘贴内容即可看到和机器人一样的风险报告（同一套 `analyzer.py` / `formatter.py`，`.env` 里配置的 API Key 对网页版同样生效）。页面本身不需要联网资源，可以直接部署到内网或没有 Telegram 的环境。

网页版额外提供一个举报入口（`POST /api/report`），行为和机器人的 `/report` 一致：只写入 `reports.jsonl` 待人工审核，不自动拉黑；提交方的 IP 只做请求限流，落盘前会和 Telegram 举报一样被哈希，不存原文。接口本身按来源 IP 做了简单的请求冷却（3 秒一次），避免被当成免费的批量查询接口刷在线情报源的额度。

## 检测逻辑

每个目标得到一个 0–100 的风险分：**≥60 高风险，25–59 可疑，<25 未发现明显风险**。每一分都附带理由，用户能看懂为什么。

**链接**
- 仿冒品牌：域名含 binance、okx、metamask、vietcombank 等品牌名，但不是官方域名。也能识别 `binanse`（拼写变形）和 `0kx`（数字替换字母）。
- 新注册域名：通过 RDAP 查询注册时间，30 天内注册的会大幅加分。
- 结构特征：常被滥用的 `.top/.xyz/.vip` 后缀、IP 直连、Punycode、直接下载 `.apk`、短链接等。
- 可选情报源：Google Safe Browsing、URLhaus（在 `.env` 配置 Key 后启用）。

**电话**：柬埔寨、缅甸、老挝号码会给出警示（提示语说明的是「陌生人主动联系时要警惕」，不是说当地号码都是骗子）；另外识别 VoIP 号码和中国虚拟运营商号段。

**USDT 地址（TRON）**：先做 Base58Check 校验，再调用 USDT 合约的 `isBlackListed` 查询是否已被 Tether 冻结，并检查地址的创建时间。被冻结的地址基本可以断定涉案。

**招聘广告**：规则覆盖中文、英文、越南语，同一类信号只计一次分。高薪本身不加分，只有「高薪 + 零门槛 / 模糊岗位」的组合才加分，这样正常的外派技术岗不会被误伤。打分最重的是「到了再签合同」「护照统一保管」，这是人口贩卖的强烈信号。

## 当前效果与局限（请如实对待）

- `data/sample_jobs.csv` 里的 63 条样本是**我人工合成的**，依据是公开报道中的园区招募特征。分类器在这份数据上 5 折交叉验证的准确率约 92%，但合成数据比真实数据「干净」，真实场景的效果会更差。
- 规则在这份样本上把 29/30 条诈骗广告判为高风险，33 条正常广告没有一条进入高风险。
- 规则可以被绕过（谐音、图片广告）。图片广告可以考虑加 OCR（例如 PaddleOCR）。
- 在线查询都做了容错：网络不通或 API 报错时会在结果里注明「查询失败」，但不会中断检测。

### 收集真实数据（下一步最有价值的事）

`data/sample_jobs.csv` 现在多了两列：`source`（`synthetic`=人工合成 / `real`=真实样本）和 `source_note`（来源说明），
用来诚实区分「模型到底是在什么数据上训练/评估的」。配套三个命令：

```bash
# 1. 把候选的真实招聘广告（朋友转发、Telegram 群公开帖子、反诈通报里描述的话术）
#    一条一个 .txt 文件放进 data/job_inbox/，具体约定见该目录下的 README
python cli.py job-review          # 交互式标注：诈骗 / 正常 / 跳过，确认后自动追加进数据集

# 2. 或者已经有现成文本和判断时，直接加一条
python cli.py job-add ad.txt --label scam --source-note "朋友转发的招工消息"

# 3. 查看数据集按类别 / 来源的统计
python cli.py job-stats

# 4. 重新训练；真实样本凑够两类之后，train 的报告里会单独给出
#    「仅看真实样本」的那一段评估（out-of-fold 预测，训练时没见过），
#    不会被合成数据的高准确率掩盖
python cli.py train
```

在真实样本数够用之前，`train` 的输出会明确提示「目前全部是在人工合成数据上的结果」——这是故意的，
避免 92% 这个数字被当成线上效果的承诺。

## 扩展方向

- 接入 Chainabuse API，查询地址的举报记录。
- 遇到短链接时自动展开，再检测最终落地页。
- 部署到服务器（一台最便宜的 VPS 就够），或者改写成 Zalo / Line 机器人。越南用户更常用 Zalo。
- 把 `/report` 收到的举报做一个简单的审核后台。

## 使用边界

- 本项目只做**防御性检测**。不要用它去攻击、入侵或「反钓」诈骗团伙。这在多数司法辖区是违法的，也会让你自己陷入危险。
- `blocklist.json` 只放来源可靠的条目。用户举报先进入 `reports.jsonl` 等待人工审核，不会自动拉黑，以免有人借举报功能误伤正常网站或号码。
- 机器人日志里不记录用户消息原文，举报人 ID 只保存哈希。
- 检测结果仅供参考。真正被骗时请第一时间报警：中国 110 或 96110，越南 113。
