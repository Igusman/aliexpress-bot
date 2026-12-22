from dotenv import load_dotenv
import os
import sys
from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, MessageHandler, TypeHandler, filters
from handlers.commands import start_command, help_command
from handlers.messages import handle_message
from handlers.results import handle_results_button
from handlers.stats import count_user, stats_command
from services.search_sessions import CALLBACK_PREFIX
from services.stats_api import start_stats_api
from services.utils import error_handler

load_dotenv()
TOKEN = os.getenv("TOKEN")

if __name__ == "__main__":
    if not TOKEN:
        sys.exit("ERROR: TOKEN environment variable is not set (Telegram bot token). Exiting.")
    missing_ali = [v for v in ("ALIEXPRESS_APP_KEY", "ALIEXPRESS_APP_SECRET") if not os.getenv(v)]
    if missing_ali:
        print(f"WARNING: {', '.join(missing_ali)} not set - AliExpress searches will fail.")

    # concurrent_updates: handle several users at once instead of queueing them.
    app = Application.builder().token(TOKEN).concurrent_updates(True).build()
    # Its own group, so it runs in addition to the handler that answers.
    app.add_handler(TypeHandler(Update, count_user, block=False), group=-1)
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(CallbackQueryHandler(handle_results_button, pattern=f"^{CALLBACK_PREFIX}:"))
    app.add_error_handler(error_handler)
    start_stats_api()
    # Named explicitly: otherwise Telegram keeps the update types of an earlier
    # setup, which may not include button presses.
    app.run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])
