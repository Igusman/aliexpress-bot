"""The buttons under the search results: "show more" and sorting."""
from telegram import Message, Update
from telegram.ext import ContextTypes

from handlers.messages import StageTimer, send_products
from services.search_sessions import (
    PAGE_SIZE,
    SORT_LABELS,
    get_session,
    parse_callback,
    results_keyboard,
)


async def handle_results_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    message = query.message
    parsed = parse_callback(query.data)
    # A message that is too old arrives without its content and can't be replied to.
    session = get_session(parsed[0], message.chat.id) if parsed and isinstance(message, Message) else None
    if session is None:
        await query.answer("החיפוש הזה כבר לא שמור. כתוב שוב את שם המוצר ואחפש מחדש.", show_alert=True)
        return
    if query.data in session.in_progress:
        await query.answer()
        return

    token, sort, offset = parsed
    page = session.ordered(sort)[offset:offset + PAGE_SIZE]
    if not page:
        await query.answer("אין עוד תוצאות.")
        return

    session.in_progress.add(query.data)
    timer = StageTimer()
    try:
        await query.answer()
        await send_products(
            message,
            context,
            page,
            timer,
            header=f"{session.query} | {SORT_LABELS[sort]} | תוצאות {offset + 1}-{offset + len(page)}",
            reply_markup=results_keyboard(token, session, sort, offset),
        )
        # The buttons moved to the new message.
        try:
            await query.edit_message_reply_markup(reply_markup=None)
        except Exception as e:
            print(f"Could not remove the old buttons: {e}")
    finally:
        session.in_progress.discard(query.data)
        timer.log(f"{session.query} [{sort} {offset}]")
