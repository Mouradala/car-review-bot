import os
import json
import asyncio
import logging
from typing import Optional

import gspread
from oauth2client.service_account import ServiceAccountCredentials
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ========= Google Sheets Helper =========
def get_gspread_client():
    creds_json = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not creds_json:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON is not set")
    try:
        info = json.loads(creds_json)
    except json.JSONDecodeError:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON")

    scope = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    credentials = ServiceAccountCredentials.from_json_keyfile_dict(info, scope)
    gc = gspread.authorize(credentials)
    return gc

def get_worksheet():
    sheet_id = os.getenv("SHEET_ID")
    if not sheet_id:
        raise RuntimeError("SHEET_ID is not set")
    gc = get_gspread_client()
    sh = gc.open_by_key(sheet_id)
    # استخدم أول ورقة أو ورقة اسمها "Car Reviews" إن وُجدت
    try:
        ws = sh.worksheet("Car Reviews")
    except gspread.WorksheetNotFound:
        ws = sh.sheet1
    return ws

def find_record(ws, query: str) -> Optional[dict]:
    # نجلب كل السجلات مرة واحدة (1000 سطر لا بأس)
    rows = ws.get_all_records()
    q = query.strip().upper()
    for r in rows:
        plate = str(r.get("plate_number", "")).upper()
        vin = str(r.get("vin", "")).upper()
        if q == plate or q == vin:
            return r
    # بحث مرن يحتوي على q داخل الحقول
    for r in rows:
        plate = str(r.get("plate_number", "")).upper()
        vin = str(r.get("vin", "")).upper()
        if q in plate or q in vin:
            return r
    return None

def format_record(r: dict) -> str:
    # نص عربي منسّق للرد
    lines = []
    lines.append("🔎 **نتيجة البحث**")
    lines.append(f"🚘 المركبة: {r.get('make','')} {r.get('model','')} — {r.get('year','')}")
    lines.append(f"🪪 اللوحة: {r.get('plate_number','')} | VIN: {r.get('vin','')}")
    lines.append(f"📍 المركز: {r.get('service_center','')}")
    status = r.get("status","Not Reviewed")
    emoji = "✅" if str(status).lower().startswith("reviewed") else "❌"
    lines.append(f"{emoji} الحالة: {status}")
    if r.get("technician_name"):
        lines.append(f"👨‍🔧 التقني: {r.get('technician_name','')} | 🗓️ التاريخ: {r.get('tech_review_date','')}")
    if r.get("notes"):
        lines.append(f"📝 ملاحظات: {r.get('notes','')}")
    lines.append(f"⏱️ آخر تحديث: {r.get('last_updated_at','')}")
    return "\n".join(lines)

# ========= Telegram Handlers =========
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = (
        "أهلاً بك! 👋\n"
        "أرسل رقم اللوحة أو رقم الـVIN للتأكد هل المركبة تمت مراجعتها عند التقني أم لا.\n\n"
        "مثال:\n"
        "`AB-1234-CD`\n"
        "`WVWZZZ1JZXW000001`\n\n"
        "أوامر مفيدة:\n"
        "/check <رقم اللوحة أو VIN>\n"
        "/help"
    )
    await update.message.reply_text(txt, disable_web_page_preview=True)

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "أرسل رقم اللوحة أو VIN مباشرة، أو استخدم:\n"
        "/check <الرقم>\n"
        "سأبحث بالتطابق المباشر والمطابقات الجزئية."
    )

async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("اكتب هكذا:\n/check AB-1234-CD")
        return
    query = " ".join(context.args).strip()
    try:
        ws = get_worksheet()
        rec = find_record(ws, query)
        if rec:
            await update.message.reply_markdown(format_record(rec))
        else:
            await update.message.reply_text("لم أجد أي مركبة بهذا الرقم. جرّب VIN أو تحقق من الإملاء.")
    except Exception as e:
        logger.exception("Error in /check")
        await update.message.reply_text(f"حصل خطأ: {e}")

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = (update.message.text or "").strip()
    if not query:
        return
    try:
        ws = get_worksheet()
        rec = find_record(ws, query)
        if rec:
            await update.message.reply_markdown(format_record(rec))
        else:
            await update.message.reply_text("لم أجد أي مركبة بهذا الرقم. استخدم VIN أو رقم لوحة آخر.")
    except Exception as e:
        logger.exception("Error in text handler")
        await update.message.reply_text(f"حصل خطأ: {e}")

async def main():
    token = os.getenv("TELEGRAM_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_TOKEN is not set")
    app = Application.builder().token(token).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("check", check_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    # Long polling
    await app.run_polling(close_loop=False)

if __name__ == "__main__":
    asyncio.run(main())
