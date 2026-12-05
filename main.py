import os, json, logging
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, PreCheckoutQueryHandler, MessageHandler, ContextTypes, filters

BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
CHANNEL_ID = os.getenv("CHANNEL_ID", "")
DB_PATH = Path("inventory.json")
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("orville")

def load_db():
    if DB_PATH.exists():
        try: return json.loads(DB_PATH.read_text(encoding="utf-8"))
        except Exception: log.exception("Database read failed")
    return {"products": {}, "next_id": 1, "orders": {}}

db = load_db()
def save_db(): DB_PATH.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
def is_admin(uid): return uid in ADMIN_IDS

def catalog_keyboard():
    rows = [[InlineKeyboardButton(p["name"], callback_data=f"view:{pid}")]
            for pid, p in db["products"].items() if p.get("status") == "available"]
    return InlineKeyboardMarkup(rows) if rows else None

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("مرحباً بك في Orville Market.\nالمنتجات المتوفرة:", reply_markup=catalog_keyboard())

async def view_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    pid = q.data.split(":", 1)[1]; p = db["products"].get(pid)
    if not p or p.get("status") != "available":
        await q.edit_message_text("هذا المنتج لم يعد متوفراً."); return
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("شراء بنجوم تليجرام ⭐", callback_data=f"buy:{pid}")],
                               [InlineKeyboardButton("رجوع", callback_data="catalog")]])
    # Public listing and product view intentionally hide the price.
    await q.edit_message_text(f'**{p["name"]}**\n{p["description"]}', reply_markup=kb, parse_mode="Markdown")

async def catalog_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text("المنتجات المتوفرة:", reply_markup=catalog_keyboard())

async def buy_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    pid = q.data.split(":", 1)[1]; p = db["products"].get(pid)
    if not p or p.get("status") != "available":
        await q.edit_message_text("المنتج غير متوفر حالياً."); return
    # Telegram Stars invoices must show the actual price at checkout.
    await context.bot.send_invoice(
        chat_id=q.from_user.id, title=p["name"][:32], description=p["description"][:255],
        payload=f"orville:{pid}:{q.from_user.id}", provider_token="", currency="XTR",
        prices=[LabeledPrice(p["name"][:32], int(p["stars"]))]
    )

async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.pre_checkout_query
    try:
        _, pid, buyer = q.invoice_payload.split(":"); p = db["products"].get(pid)
        valid = p is not None and p.get("status") == "available" and int(buyer) == q.from_user.id and q.currency == "XTR" and q.total_amount == int(p["stars"])
    except Exception: valid = False
    await q.answer(ok=valid, error_message=None if valid else "المنتج لم يعد متاحاً. حدّث القائمة.")

async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sp = update.message.successful_payment
    try:
        _, pid, buyer = sp.invoice_payload.split(":"); p = db["products"].get(pid)
        if not p or p.get("status") != "available" or int(buyer) != update.effective_user.id:
            await update.message.reply_text("وصل إشعار الدفع، لكن يلزم مراجعة الإدارة."); return
        p["status"] = "sold"; p["buyer_id"] = update.effective_user.id
        db["orders"][sp.telegram_payment_charge_id] = {"product_id": pid, "buyer_id": update.effective_user.id, "status": "paid"}
        save_db()
        await update.message.reply_text(f'تم الدفع بنجاح ⭐\nطلبك: {p["name"]}\nستتواصل الإدارة معك لإتمام التسليم.')
        if CHANNEL_ID and p.get("channel_message_id"):
            await context.bot.edit_message_text(chat_id=CHANNEL_ID, message_id=p["channel_message_id"], text=f'🟢 {p["name"]}\nالحالة: مباع')
        for admin in ADMIN_IDS:
            try: await context.bot.send_message(admin, f'تم بيع {p["name"]} للمستخدم {update.effective_user.id}.')
            except Exception: pass
    except Exception:
        log.exception("Payment handling failed")
        await update.message.reply_text("تم استلام إشعار الدفع. يرجى التواصل مع الإدارة.")

async def add_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    parts = [x.strip() for x in update.message.text.partition(" ")[2].split("|")]
    if len(parts) != 3 or not parts[0] or not parts[2].isdigit() or int(parts[2]) < 1:
        await update.message.reply_text("الاستخدام:\n/add اسم المنتج | الوصف | عدد النجوم (السعر لا يظهر للزبائن قبل الدفع)")
        return
    pid = str(db["next_id"]); db["next_id"] += 1
    db["products"][pid] = {"name": parts[0], "description": parts[1], "stars": int(parts[2]), "status": "available"}
    save_db(); await update.message.reply_text(f"تمت إضافة المنتج رقم {pid}.")
    await publish_product(pid, context)

async def publish_product(pid, context):
    if not CHANNEL_ID: return
    p = db["products"][pid]
    try:
        msg = await context.bot.send_message(CHANNEL_ID, f'🛍 {p["name"]}\n{p["description"]}\nالحالة: متوفر')
        p["channel_message_id"] = msg.message_id; save_db()
    except Exception: log.exception("Channel publish failed")

async def list_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    lines = [f'{pid}. {p["name"]} | {p["stars"]} نجمة | {p["status"]}' for pid,p in db["products"].items()]
    await update.message.reply_text("\n".join(lines) if lines else "المخزون فارغ.")

async def delete_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update.effective_user.id): return
    if not context.args: await update.message.reply_text("الاستخدام: /delete رقم_المنتج"); return
    pid = context.args[0]; p = db["products"].get(pid)
    if not p: await update.message.reply_text("رقم المنتج غير موجود."); return
    p["status"] = "removed"; save_db(); await update.message.reply_text("تم إخفاء المنتج من قائمة المتجر.")

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("products", start))
    app.add_handler(CommandHandler("add", add_product))
    app.add_handler(CommandHandler("list", list_admin))
    app.add_handler(CommandHandler("delete", delete_product))
    app.add_handler(CallbackQueryHandler(view_product, pattern=r"^view:"))
    app.add_handler(CallbackQueryHandler(buy_product, pattern=r"^buy:"))
    app.add_handler(CallbackQueryHandler(catalog_callback, pattern=r"^catalog$"))
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__": main()
