import logging
import os
import re
import psycopg2
from datetime import datetime, timedelta
from calendar import monthrange
from dotenv import load_dotenv
from telegram import (
    Update, ReplyKeyboardMarkup, KeyboardButton, 
    ReplyKeyboardRemove, InlineKeyboardMarkup, InlineKeyboardButton
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    ConversationHandler, CallbackQueryHandler,
    filters, ContextTypes, CallbackContext
)

# ------------------- LOGGING -------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ------------------- ENV LOAD -------------------
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID"))

DB_NAME = os.getenv("DB_NAME", "metro_bot")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "12345")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")

# ------------------- DATABASE -------------------
conn = psycopg2.connect(
    dbname=DB_NAME,
    user=DB_USER,
    password=DB_PASSWORD,
    host=DB_HOST,
    port=DB_PORT
)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS foydalanuvchilar (
    id SERIAL PRIMARY KEY,
    tg_id BIGINT UNIQUE NOT NULL,
    ism_familiya TEXT,
    telefon TEXT
)
""")
cursor.execute("""
CREATE TABLE IF NOT EXISTS murojaatlar (
    id SERIAL PRIMARY KEY,
    foydalanuvchi_id INT REFERENCES foydalanuvchilar(id) ON DELETE CASCADE,
    izoh TEXT,
    hujjat TEXT,
    hodisa_vaqti TEXT,
    joylashuv TEXT,
    yaratildi TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    oqildi BOOLEAN DEFAULT FALSE
)
""")
conn.commit()

# ------------------- STATES -------------------
(NAME, PHONE, COMMENT, DOCUMENT, TIME, LOCATION, CONFIRM) = range(7)

# ------------------- START -------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_id = update.message.from_user.id

    cursor.execute("SELECT id, ism_familiya, telefon FROM foydalanuvchilar WHERE tg_id=%s", (tg_id,))
    user = cursor.fetchone()

    if user:
        # Agar user allaqachon ro‘yxatda bo‘lsa
        ism, tel = user[1], user[2]
        await update.message.reply_text(
            f"👤 Ism: {ism}\n📞 Tel: {tel}\n\n✅ Siz bazada borsiz!"
        )
        # User yoki admin uchun tugmalar
        if tg_id == ADMIN_ID:
            buttons = [
                ["/start", "/mening_murojaatlarim"],
                ["/murojaatlar", "/yangi_murojaat_yuborish"]
            ]
        else:
            buttons = [
                ["/start", "/mening_murojaatlarim"],
                ["/yangi_murojaat_yuborish"]
            ]
        await update.message.reply_text(
            "Quyidagi menyudan foydalanishingiz mumkin:",
            reply_markup=ReplyKeyboardMarkup(buttons, resize_keyboard=True)
        )
        return ConversationHandler.END
    else:
        # Yangi foydalanuvchi bo‘lsa ism va familiya so‘raymiz
        await update.message.reply_text("Assalomu alaykum! Ism va familyangizni kiriting:")
        return NAME




# ------------------- YANGI MUROJAAT BOSHQARUV -------------------
async def yangi_murojaat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Holat yuzasidan to'liq ma'lumot bering:", reply_markup=ReplyKeyboardRemove())
    return COMMENT


# ------------------- MENING MUROJAATLARIM -------------------
async def mening_murojaatlarim(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tg_id = update.message.from_user.id
    cursor.execute("SELECT id FROM foydalanuvchilar WHERE tg_id=%s", (tg_id,))
    user = cursor.fetchone()
    if not user:
        await update.message.reply_text("❌ Sizning ma'lumotlaringiz topilmadi.")
        return

    user_id = user[0]

    cursor.execute("""
        SELECT f.ism_familiya, f.telefon, m.izoh, m.hodisa_vaqti, 
               m.joylashuv, m.yaratildi, m.hujjat
        FROM murojaatlar m
        JOIN foydalanuvchilar f ON m.foydalanuvchi_id = f.id
        WHERE m.foydalanuvchi_id=%s
        ORDER BY m.yaratildi DESC
    """, (user_id,))
    records = cursor.fetchall()

    if not records:
        await update.message.reply_text("📭 Sizda hali murojaatlar yo‘q.")
    else:
        for ism, tel, izoh, vaqti, joy, sana, hujjat in records:
            text = (
                f"👤 {ism}\n📞 {tel}\n\n"
                f"📝 {izoh}\n📅 {vaqti}\n📍 {joy}\n⏰ {sana}"
            )
            if hujjat:
                try:
                    await context.bot.send_photo(chat_id=tg_id, photo=hujjat, caption=text)
                except:
                    try:
                        await context.bot.send_video(chat_id=tg_id, video=hujjat, caption=text)
                    except:
                        await context.bot.send_document(chat_id=tg_id, document=hujjat, caption=text)
            else:
                await context.bot.send_message(chat_id=tg_id, text=text)



# ------------------- NAME -------------------
async def get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["name"] = update.message.text
    await update.message.reply_text(
        "Iltimos, ishlab turgan telefon raqamingizni kiriting (+998931234567 ko‘rinishida):"
    )
    return PHONE

# ------------------- PHONE -------------------
async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = update.message.text.strip()
    if not re.match(r"^\+998\d{9}$", phone):
        await update.message.reply_text("❌ Telefon raqami noto‘g‘ri. Masalan: +998931234567")
        return PHONE

    context.user_data["phone"] = phone
    await update.message.reply_text("Holat yuzasidan ma'lumot bering:", reply_markup=ReplyKeyboardRemove())
    return COMMENT

# ------------------- COMMENT -------------------
async def get_comment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["comment"] = update.message.text
    await update.message.reply_text("Holat bo‘yicha rasm yoki video yuboring (agar bo'lmasa sha):")
    return DOCUMENT

# ------------------- DOCUMENT -------------------
async def get_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    file_id = None
    if update.message.document:
        file_id = update.message.document.file_id
    elif update.message.photo:
        file_id = update.message.photo[-1].file_id
    elif update.message.video:
        file_id = update.message.video.file_id

    if file_id:
        context.user_data["document"] = file_id
        await show_calendar(update, context)
        return TIME
    else:
        await update.message.reply_text("❌ Faqat rasm, hujjat yoki video yuboring.")
        return DOCUMENT

# ------------------- CALENDAR -------------------
async def show_calendar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    now = datetime.now()
    year, month = now.year, now.month
    days_in_month = monthrange(year, month)[1]

    keyboard = []
    row = []
    for day in range(1, days_in_month + 1):
        row.append(InlineKeyboardButton(str(day), callback_data=f"day_{day}"))
        if len(row) == 7:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)

    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("📅 Hodisa kunini tanlang:", reply_markup=reply_markup)

async def calendar_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data.startswith("day_"):
        day = int(query.data.split("_")[1])
        now = datetime.now()
        selected_date = datetime(now.year, now.month, day)
        context.user_data["incident_date"] = selected_date.strftime("%Y-%m-%d")

        await query.edit_message_text(
            f"✅ Sana tanlandi: {context.user_data['incident_date']}\n\n"
            "🕒 Endi hodisa vaqtini kiriting (masalan: 14:30):"
        )
        return TIME

# ------------------- TIME -------------------
async def get_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_time = update.message.text.strip()
    try:
        datetime.strptime(user_time, "%H:%M")
        full_datetime = f"{context.user_data['incident_date']} {user_time}"
        context.user_data["incident_time"] = full_datetime

        await update.message.reply_text(
            f"✅ Hodisa vaqti tanlandi: {full_datetime}\n\n"
            "📍 Hodisa joyi:"
        )
        return LOCATION
    except ValueError:
        await update.message.reply_text("❌ Noto‘g‘ri format. Masalan: 09:45")
        return TIME

# ------------------- LOCATION -------------------
async def get_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["location"] = update.message.text
    text = (
        f"👤 Ism: {context.user_data.get('name', 'oldingi maʼlumot')}\n"
        f"📞 Tel: {context.user_data.get('phone', 'oldingi maʼlumot')}\n"
        f"📝 Hodisa: {context.user_data['comment']}\n"
        f"📅 Vaqt: {context.user_data['incident_time']}\n"
        f"📍 Joy: {context.user_data['location']}\n"
    )
    confirm_btns = [["✅ Ha", "❌ Yo‘q"]]
    await update.message.reply_text(
        text + "\nTasdiqlaysizmi?",
        reply_markup=ReplyKeyboardMarkup(confirm_btns, one_time_keyboard=True, resize_keyboard=True)
    )
    return CONFIRM


# ------------------- CONFIRM -------------------
async def confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message.text.startswith("✅"):
        tg_id = update.message.from_user.id

        cursor.execute("SELECT id FROM foydalanuvchilar WHERE tg_id=%s", (tg_id,))
        user = cursor.fetchone()
        if not user:
            cursor.execute(
                "INSERT INTO foydalanuvchilar (tg_id, ism_familiya, telefon) VALUES (%s, %s, %s) RETURNING id",
                (tg_id, context.user_data["name"], context.user_data["phone"])
            )
            user_id = cursor.fetchone()[0]
        else:
            user_id = user[0]

        cursor.execute(
            """
            INSERT INTO murojaatlar (foydalanuvchi_id, izoh, hujjat, hodisa_vaqti, joylashuv)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                user_id,
                context.user_data["comment"],
                context.user_data["document"],
                context.user_data["incident_time"],
                context.user_data["location"],
            )
        )
        conn.commit()

        # Adminga yuborish
        cursor.execute("SELECT ism_familiya FROM foydalanuvchilar WHERE id=%s", (user_id,))
        ism = cursor.fetchone()[0]
        await context.bot.send_message(ADMIN_ID, f"📩 Yangi murojaat keldi: {ism}")

        # ✅ Foydalanuvchiga menyu tugmalari qaytariladi
        if tg_id == ADMIN_ID:
            buttons = [
                ["/start", "/mening_murojaatlarim"],
                ["/murojaatlar", "/yangi_murojaat_yuborish"]
            ]
        else:
            buttons = [
                ["/start", "/mening_murojaatlarim"],
                ["/yangi_murojaat_yuborish"]
            ]

        await update.message.reply_text(
            "✅ Murojaatingiz qabul qilindi.\n\nQuyidagi menyudan foydalanishingiz mumkin:",
            reply_markup=ReplyKeyboardMarkup(buttons, resize_keyboard=True)
        )

    else:
        await update.message.reply_text("❌ Bekor qilindi.", reply_markup=ReplyKeyboardRemove())

    return ConversationHandler.END


# ------------------- HELP MENU -------------------
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id
    if user_id == ADMIN_ID:
        text = "ℹ️ Buyruqlar:\n/start\n/help\n/mening_murojaatlarim\n/murojaatlar"
    else:
        text = "ℹ️ Buyruqlar:\n/start\n/help\n/mening_murojaatlarim"
    await update.message.reply_text(text)

# ------------------- ADMIN MENU -------------------
async def murojaatlar(update: Update, context: CallbackContext):
    if update.message.from_user.id != ADMIN_ID:
        await update.message.reply_text("❌ Bu buyruq faqat admin uchun.")
        return

    keyboard = [
        [InlineKeyboardButton("📭 O‘qilmagan murojaatlar", callback_data="murojaat_unread")],
        [InlineKeyboardButton("📅 Sana bo‘yicha murojaatlar", callback_data="murojaat_by_date")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("Admin menyusi:", reply_markup=reply_markup)


# ------------------- ADMIN CALLBACK HANDLER (TO'LIQ, JOIN BILAN) -------------------
async def murojaat_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    try:
        # --- O‘QILMAGAN MUROJAATLAR (foydalanuvchi ma'lumotlari bilan JOIN) ---
        if query.data == "murojaat_unread":
            cursor.execute("""
                SELECT m.id, f.ism_familiya, f.telefon, m.izoh, m.hodisa_vaqti,
                       m.joylashuv, m.yaratildi, m.hujjat
                FROM murojaatlar m
                LEFT JOIN foydalanuvchilar f ON m.foydalanuvchi_id = f.id
                WHERE m.oqildi = FALSE
                ORDER BY m.yaratildi DESC
            """)
            records = cursor.fetchall()

            if not records:
                await query.edit_message_text("📭 O‘qilmagan murojaatlar yo‘q.")
                return

            ids_to_mark = []
            for rec in records:
                mid, ism_familiya, telefon, izoh, vaqti, joy, sana, hujjat = rec
                ids_to_mark.append(mid)
                name = ism_familiya or "—"
                phone = telefon or "—"
                text = (
                    f"👤 {name}\n📞 {phone}\n\n"
                    f"📝 {izoh}\n📅 {vaqti}\n📍 {joy}\n⏰ {sana}"
                )

                # media yuborish: birinchi rasm, keyin video, oxirida document
                if hujjat:
                    sent = False
                    try:
                        await context.bot.send_photo(chat_id=ADMIN_ID, photo=hujjat, caption=text)
                        sent = True
                    except Exception:
                        pass
                    if not sent:
                        try:
                            await context.bot.send_video(chat_id=ADMIN_ID, video=hujjat, caption=text)
                            sent = True
                        except Exception:
                            pass
                    if not sent:
                        try:
                            await context.bot.send_document(chat_id=ADMIN_ID, document=hujjat, caption=text)
                        except Exception as ex:
                            # agar yuborishda xato bo'lsa, oddiy xabar yuboramiz
                            await context.bot.send_message(chat_id=ADMIN_ID, text=text + f"\n\n(📎 Fayl yuborib bo'lmadi: {ex})")
                else:
                    await context.bot.send_message(chat_id=ADMIN_ID, text=text)

            # faqat tanlangan yozuvlarni oqildi=True qilamiz
            if ids_to_mark:
                cursor.execute("UPDATE murojaatlar SET oqildi=TRUE WHERE id IN %s", (tuple(ids_to_mark),))
                conn.commit()

            await query.edit_message_text("✅ O‘qilmagan murojaatlar adminga yuborildi.")

        # --- SANA BO‘YICHA KALENDAR (oyning barcha kunlari) ---
        elif query.data == "murojaat_by_date":
            now = datetime.now()
            year, month = now.year, now.month
            days_in_month = monthrange(year, month)[1]

            keyboard = []
            row = []
            for day in range(1, days_in_month + 1):
                # callback: murojaat_date_YYYY-MM-DD
                row.append(InlineKeyboardButton(str(day), callback_data=f"murojaat_date_{year}-{month:02d}-{day:02d}"))
                if len(row) == 7:
                    keyboard.append(row)
                    row = []
            if row:
                keyboard.append(row)

            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text("📅 Qaysi kun murojaatlarini ko‘rasiz?", reply_markup=reply_markup)

        # --- TANLANGAN SANADAGI MUROJAATLAR (JOIN bilan) ---
        elif query.data.startswith("murojaat_date_"):
            selected_date = query.data.replace("murojaat_date_", "")
            cursor.execute("""
                SELECT m.id, f.ism_familiya, f.telefon, m.izoh, m.hodisa_vaqti,
                       m.joylashuv, m.yaratildi, m.hujjat
                FROM murojaatlar m
                LEFT JOIN foydalanuvchilar f ON m.foydalanuvchi_id = f.id
                WHERE DATE(m.yaratildi) = %s
                ORDER BY m.yaratildi DESC
            """, (selected_date,))
            records = cursor.fetchall()

            if not records:
                await query.edit_message_text(f"📭 {selected_date} kuni murojaatlar yo‘q.")
                return

            await query.edit_message_text(f"📅 {selected_date} kungi murojaatlar:")
            for rec in records:
                mid, ism_familiya, telefon, izoh, vaqti, joy, sana, hujjat = rec
                name = ism_familiya or "—"
                phone = telefon or "—"
                text = (
                    f"👤 {name}\n📞 {phone}\n\n"
                    f"📝 {izoh}\n📅 {vaqti}\n📍 {joy}\n⏰ {sana}"
                )
                if hujjat:
                    sent = False
                    try:
                        await context.bot.send_photo(chat_id=ADMIN_ID, photo=hujjat, caption=text)
                        sent = True
                    except Exception:
                        pass
                    if not sent:
                        try:
                            await context.bot.send_video(chat_id=ADMIN_ID, video=hujjat, caption=text)
                            sent = True
                        except Exception:
                            pass
                    if not sent:
                        try:
                            await context.bot.send_document(chat_id=ADMIN_ID, document=hujjat, caption=text)
                        except Exception as ex:
                            await context.bot.send_message(chat_id=ADMIN_ID, text=text + f"\n\n(📎 Fayl yuborib bo'lmadi: {ex})")
                else:
                    await context.bot.send_message(chat_id=ADMIN_ID, text=text)

    except Exception as e:
        conn.rollback()
        # original inline xabarni xato bilan yangilaymiz
        try:
            await query.edit_message_text(f"❌ Xatolik: {e}")
        except Exception:
            # agar edit qila olmasa, oddiy xabar yubor
            await context.bot.send_message(chat_id=ADMIN_ID, text=f"❌ Xatolik: {e}")


# ------------------- MAIN -------------------
def main():
    application = Application.builder().token(BOT_TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[CommandHandler("start", start), CommandHandler("yangi_murojaat_yuborish", yangi_murojaat)],
        states={
            NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_name)],
            PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
            COMMENT: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_comment)],
            DOCUMENT: [MessageHandler((filters.Document.ALL | filters.PHOTO | filters.VIDEO), get_document)],
            TIME: [
                CallbackQueryHandler(calendar_handler),
                MessageHandler(filters.TEXT & ~filters.COMMAND, get_time)
            ],
            LOCATION: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_location)],
            CONFIRM: [MessageHandler(filters.TEXT & ~filters.COMMAND, confirm)],
        },
        fallbacks=[]
    )

    application.add_handler(conv_handler)
    application.add_handler(CommandHandler("mening_murojaatlarim", mening_murojaatlarim))
    application.add_handler(CommandHandler("murojaatlar", murojaatlar))
    application.add_handler(CallbackQueryHandler(murojaat_callback, pattern="^murojaat_"))# faqat admin uchun

    application.run_polling()

if __name__ == "__main__":
    main()
