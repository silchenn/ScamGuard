"""防骗查询 Telegram 机器人。

用法：在 .env 里填好 TELEGRAM_BOT_TOKEN（找 @BotFather 申请），然后 python bot.py
"""
from __future__ import annotations

import logging
import time

import httpx
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from antiscam import blocklist
from antiscam.analyzer import analyze_text
from antiscam.config import settings
from antiscam.formatter import format_report

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # 不要把带 token 的请求 URL 打进日志
log = logging.getLogger("antiscam-bot")

COOLDOWN_SECONDS = 3
TG_LIMIT = 4000

WELCOME = (
    "👋 我是防骗查询助手。\n\n"
    "把可疑的内容直接发给我（或转发给我）：\n"
    "• 网址链接 —— 检查是否仿冒交易所 / 银行、域名是否刚注册\n"
    "• 电话号码 —— 查看归属地和风险特征\n"
    "• USDT / 加密货币地址 —— 检查是否已被冻结、是否新地址\n"
    "• 招聘广告 —— 识别「东南亚高薪」类虚假招聘\n\n"
    "命令：\n"
    "/job <招聘文字> —— 强制按招聘信息检测\n"
    "/report <网址/号码/地址> <说明> —— 举报诈骗信息（人工审核后加入黑名单）\n"
    "/help —— 显示本说明"
)


def _split(text: str) -> list[str]:
    chunks, buf = [], ""
    for block in text.split("\n\n"):
        if len(buf) + len(block) + 2 > TG_LIMIT and buf:
            chunks.append(buf)
            buf = ""
        buf = f"{buf}\n\n{block}" if buf else block
    if buf:
        chunks.append(buf)
    return [c[:TG_LIMIT] for c in chunks]


def _rate_limited(context: ContextTypes.DEFAULT_TYPE) -> bool:
    now = time.monotonic()
    last = context.user_data.get("last_query", 0.0)
    if now - last < COOLDOWN_SECONDS:
        return True
    context.user_data["last_query"] = now
    return False


async def _reply_analysis(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, force_job: bool) -> None:
    if _rate_limited(context):
        await update.effective_message.reply_text("请稍等几秒再查询 🙏")
        return
    await update.effective_chat.send_action(ChatAction.TYPING)
    client: httpx.AsyncClient = context.application.bot_data["http"]
    try:
        report = await analyze_text(text, client=client, force_job=force_job)
        reply = format_report(report)
    except Exception:
        log.exception("analysis failed")
        reply = "检测时出错了，请稍后再试。"
    for chunk in _split(reply):
        await update.effective_message.reply_text(chunk, disable_web_page_preview=True)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(WELCOME)


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    text = msg.text or msg.caption or ""
    if text.strip():
        await _reply_analysis(update, context, text, force_job=False)


async def job(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = " ".join(context.args)
    if not text:
        await update.effective_message.reply_text("用法：/job 后面粘贴完整的招聘广告文字")
        return
    await _reply_analysis(update, context, text, force_job=True)


async def report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.effective_message.reply_text("用法：/report <网址/号码/地址> <简单说明你遇到了什么>")
        return
    target, note = context.args[0], " ".join(context.args[1:])
    blocklist.submit_report(target, note, update.effective_user.id if update.effective_user else None)
    await update.effective_message.reply_text(
        "✅ 已收到举报，审核后会加入黑名单。谢谢你帮助其他人避开陷阱！\n"
        "如果你已经被骗，请同时向警方报案。")


async def post_init(app: Application) -> None:
    app.bot_data["http"] = httpx.AsyncClient(timeout=settings.http_timeout,
                                             headers={"User-Agent": "antiscam-toolkit/0.1"})


async def post_shutdown(app: Application) -> None:
    await app.bot_data["http"].aclose()


def main() -> None:
    if not settings.telegram_token:
        raise SystemExit("请先在 .env 里设置 TELEGRAM_BOT_TOKEN（向 @BotFather 申请）")
    app = (Application.builder().token(settings.telegram_token)
           .post_init(post_init).post_shutdown(post_shutdown).build())
    app.add_handler(CommandHandler(["start", "help"], start))
    app.add_handler(CommandHandler("job", job))
    app.add_handler(CommandHandler("report", report))
    app.add_handler(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, on_text))
    log.info("机器人已启动")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
