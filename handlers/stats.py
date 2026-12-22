"""Usage statistics: counting users, and the owner's /stats command."""
import asyncio
import os

from telegram import Update
from telegram.constants import ChatType
from telegram.ext import ContextTypes

from services.stats import build_report, record_user


async def count_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if user and not user.is_bot:
        await record_user(user.id)


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Never in a group, where others would see the answer.
    if update.effective_chat.type != ChatType.PRIVATE:
        return
    user_id = str(update.effective_user.id)
    owner_id = os.getenv("OWNER_TELEGRAM_ID", "").strip()
    if not owner_id:
        await update.message.reply_text(
            "הסטטיסטיקות עוד לא הופעלו. בעל הבוט צריך להגדיר ב-Railway משתנה בשם OWNER_TELEGRAM_ID "
            f"עם מספר הטלגרם שלו.\n\nהמספר שלך: {user_id}"
        )
        return
    if user_id != owner_id:
        return  # as if the command does not exist
    await update.message.reply_text(await asyncio.to_thread(build_report), disable_web_page_preview=True)
