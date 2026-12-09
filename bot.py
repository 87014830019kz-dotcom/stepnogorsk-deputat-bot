
# Бот обращений к депутату - депутат сам отвечает
# Библиотека: aiogram 3.x
# Запуск: python bot.py
# Переменные окружения: BOT_TOKEN, ADMIN_IDS (через запятую, например: 123456789,987654321)

import asyncio
import sqlite3
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiohttp import web, ClientSession

BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬТЕ_ТОКЕН_ОТ_BOTFATHER")
ADMIN_IDS = [int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()]

# Если не задали через env - впишите ID депутата прямо тут:
if not ADMIN_IDS:
    ADMIN_IDS = [804438861]  # ID депутата Динары (dina) из @userinfobot

DB = "appeals.db"

# ---------- БАЗА ----------
def init_db():
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS appeals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        username TEXT,
        fio TEXT,
        address TEXT,
        topic TEXT,
        text TEXT,
        phone TEXT,
        status TEXT DEFAULT 'Новое',
        created_at TEXT,
        admin_msg_id INTEGER,
        admin_chat_id INTEGER
    )
    """)
    conn.commit()
    conn.close()

def add_appeal(user_id, username, fio, address, topic, text, phone):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("INSERT INTO appeals (user_id, username, fio, address, topic, text, phone, created_at) VALUES (?,?,?,?,?,?,?,?)",
                (user_id, username, fio, address, topic, text, phone, datetime.now().strftime("%d.%m.%Y %H:%M")))
    appeal_id = cur.lastrowid
    conn.commit()
    conn.close()
    return appeal_id

def get_appeal_by_admin_msg(admin_msg_id):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT id, user_id, fio, address, topic, text, phone, status FROM appeals WHERE admin_msg_id=?", (admin_msg_id,))
    row = cur.fetchone()
    conn.close()
    return row

def update_admin_msg(appeal_id, msg_id, chat_id):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("UPDATE appeals SET admin_msg_id=?, admin_chat_id=? WHERE id=?", (msg_id, chat_id, appeal_id))
    conn.commit()
    conn.close()

def update_status(appeal_id, status):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("UPDATE appeals SET status=? WHERE id=?", (status, appeal_id))
    conn.commit()
    conn.close()

def get_user_appeals(user_id):
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT id, topic, status, created_at FROM appeals WHERE user_id=? ORDER BY id DESC LIMIT 10", (user_id,))
    rows = cur.fetchall()
    conn.close()
    return rows

# ---------- СОСТОЯНИЯ ----------
class AppealForm(StatesGroup):
    fio = State()
    address = State()
    topic = State()
    text = State()
    phone = State()

class AdminReply(StatesGroup):
    waiting_text = State()

TOPICS = ["🏠 ЖКХ", "🛣 Дороги", "🌳 Благоустройство", "👨‍👩‍👧 Соц. помощь", "🏥 Здравоохранение", "📚 Образование", "❓ Другое"]

def topic_keyboard():
    kb = InlineKeyboardBuilder()
    for t in TOPICS:
        kb.button(text=t, callback_data=f"topic:{t}")
    kb.adjust(2)
    return kb.as_markup()

def admin_keyboard(appeal_id):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💬 Ответить", callback_data=f"reply:{appeal_id}")],
        [InlineKeyboardButton(text="✅ Взять в работу", callback_data=f"work:{appeal_id}"),
         InlineKeyboardButton(text="✔️ Решено", callback_data=f"done:{appeal_id}")],
    ])

def main_keyboard():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📝 Оставить обращение")],
        [KeyboardButton(text="📋 Мои обращения")]
    ], resize_keyboard=True)

# ---------- БОТ ----------
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

@dp.message(CommandStart())
async def start(message: types.Message, state: FSMContext):
    await state.clear()
    text = (
        "Здравствуйте! 👋\n\n"
        "Это официальный бот для обращений к депутату.\n\n"
        "Здесь вы можете оставить обращение, а депутат лично ответит вам здесь же.\n\n"
        "Нажимая «Оставить обращение», вы даете согласие на обработку персональных данных для рассмотрения обращения.\n\n"
        "Нажмите кнопку ниже 👇"
    )
    await message.answer(text, reply_markup=main_keyboard())

@dp.message(F.text == "📝 Оставить обращение")
async def start_appeal(message: types.Message, state: FSMContext):
    await state.set_state(AppealForm.fio)
    await message.answer("Шаг 1 из 5\n\nНапишите ваши ФИО полностью:\n\nПример: Ахметов Ерлан Серикович", reply_markup=ReplyKeyboardRemove())

@dp.message(F.text == "📋 Мои обращения")
async def my_appeals(message: types.Message):
    rows = get_user_appeals(message.from_user.id)
    if not rows:
        await message.answer("У вас пока нет обращений.", reply_markup=main_keyboard())
        return
    txt = "📋 Ваши обращения:\n\n"
    for r in rows:
        txt += f"№{r[0]} • {r[1]} • Статус: {r[2]} • {r[3]}\n"
    await message.answer(txt, reply_markup=main_keyboard())

@dp.message(AppealForm.fio)
async def get_fio(message: types.Message, state: FSMContext):
    await state.update_data(fio=message.text)
    await state.set_state(AppealForm.address)
    await message.answer("Шаг 2 из 5\n\nВаш адрес / микрорайон:\n\nПример: г. Степногорск, мкр. 4, д. 12, кв. 45")

@dp.message(AppealForm.address)
async def get_address(message: types.Message, state: FSMContext):
    await state.update_data(address=message.text)
    await state.set_state(AppealForm.topic)
    await message.answer("Шаг 3 из 5\n\nВыберите тему обращения:", reply_markup=topic_keyboard())

@dp.callback_query(F.data.startswith("topic:"))
async def get_topic(callback: types.CallbackQuery, state: FSMContext):
    topic = callback.data.split(":", 1)[1]
    await state.update_data(topic=topic)
    await state.set_state(AppealForm.text)
    await callback.message.answer("Шаг 4 из 5\n\nОпишите вашу проблему подробно:\n\nЧто случилось, когда, что уже делали?")
    await callback.answer()

@dp.message(AppealForm.text)
async def get_text(message: types.Message, state: FSMContext):
    await state.update_data(text=message.text)
    await state.set_state(AppealForm.phone)
    await message.answer(
        "Шаг 5 из 5\n\nВаш телефон для связи (можно пропустить):\n\nНапишите номер или нажмите /skip",
        reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Пропустить")]], resize_keyboard=True)
    )

@dp.message(Command("skip"), AppealForm.phone)
async def skip_phone(message: types.Message, state: FSMContext):
    await finish_appeal(message, state, phone="Не указан")

@dp.message(F.text == "Пропустить", AppealForm.phone)
async def skip_phone_btn(message: types.Message, state: FSMContext):
    await finish_appeal(message, state, phone="Не указан")

@dp.message(AppealForm.phone)
async def get_phone(message: types.Message, state: FSMContext):
    await finish_appeal(message, state, phone=message.text)

async def finish_appeal(message: types.Message, state: FSMContext, phone: str):
    data = await state.get_data()
    appeal_id = add_appeal(
        message.from_user.id,
        message.from_user.username or "",
        data.get("fio"), data.get("address"), data.get("topic"), data.get("text"), phone
    )

    # Жителю
    await message.answer(
        f"✅ Ваше обращение №{appeal_id} принято!\n\n"
        f"Тема: {data.get('topic')}\n"
        f"Статус: Новое\n\n"
        "Депутат лично прочитает и ответит вам здесь, в этом чате. Обычно в течение 3 рабочих дней.\n"
        "Вы можете посмотреть статус в «Мои обращения».",
        reply_markup=main_keyboard()
    )

    # Депутату - карточка
    card = (
        f"📩 <b>НОВОЕ ОБРАЩЕНИЕ №{appeal_id}</b>\n\n"
        f"👤 ФИО: {data.get('fio')}\n"
        f"📍 Адрес: {data.get('address')}\n"
        f"📂 Тема: {data.get('topic')}\n"
        f"📞 Телефон: {phone}\n"
        f"👤 Username: @{message.from_user.username or 'нет'}\n"
        f"🕒 Дата: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
        f"📝 Текст:\n{data.get('text')}\n\n"
        f"<i>Чтобы ответить — нажмите «💬 Ответить» или просто сделайте Reply на это сообщение и напишите ответ.</i>"
    )
    for admin_id in ADMIN_IDS:
        try:
            sent = await bot.send_message(admin_id, card, parse_mode="HTML", reply_markup=admin_keyboard(appeal_id))
            update_admin_msg(appeal_id, sent.message_id, admin_id)
        except Exception as e:
            print(f"Не смог отправить админу {admin_id}: {e}")

    await state.clear()

# ---------- ОТВЕТ ДЕПУТАТА ----------

@dp.callback_query(F.data.startswith("reply:"))
async def admin_reply_btn(callback: types.CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        await callback.answer("Только для депутата", show_alert=True)
        return
    appeal_id = int(callback.data.split(":")[1])
    await state.update_data(reply_to=appeal_id)
    await state.set_state(AdminReply.waiting_text)
    await callback.message.answer(f"✍️ Напишите ответ на обращение №{appeal_id}.\nОн сразу уйдет жителю.")
    await callback.answer()

@dp.callback_query(F.data.startswith("work:"))
async def admin_work(callback: types.CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    appeal_id = int(callback.data.split(":")[1])
    update_status(appeal_id, "В работе")
    await callback.answer("Статус: В работе")
    # Уведомить жителя
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM appeals WHERE id=?", (appeal_id,))
    row = cur.fetchone()
    conn.close()
    if row:
        try:
            await bot.send_message(row[0], f"🔄 Обращение №{appeal_id} взято в работу депутатом.")
        except: pass

@dp.callback_query(F.data.startswith("done:"))
async def admin_done(callback: types.CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    appeal_id = int(callback.data.split(":")[1])
    update_status(appeal_id, "Решено")
    await callback.answer("Статус: Решено")
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM appeals WHERE id=?", (appeal_id,))
    row = cur.fetchone()
    conn.close()
    if row:
        try:
            await bot.send_message(row[0], f"✅ Обращение №{appeal_id} помечено как решенное. Спасибо за обращение!")
        except: pass

# Депутат отвечает текстом в состоянии ожидания
@dp.message(AdminReply.waiting_text)
async def admin_send_reply(message: types.Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    data = await state.get_data()
    appeal_id = data.get("reply_to")
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM appeals WHERE id=?", (appeal_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        await message.answer("Обращение не найдено")
        await state.clear()
        return
    user_id = row[0]
    try:
        await bot.send_message(user_id, f"💬 <b>Депутат ответил на ваше обращение №{appeal_id}:</b>\n\n{message.text}", parse_mode="HTML")
        update_status(appeal_id, "Отвечено")
        await message.answer(f"✅ Ответ на №{appeal_id} отправлен жителю.")
    except Exception as e:
        await message.answer(f"❌ Не удалось отправить: {e}")
    await state.clear()

# Депутат отвечает через Reply на карточку обращения (самый удобный способ)
@dp.message(F.reply_to_message, F.from_user.id.in_(ADMIN_IDS))
async def admin_reply_via_reply(message: types.Message):
    replied_id = message.reply_to_message.message_id
    row = get_appeal_by_admin_msg(replied_id)
    if not row:
        return
    appeal_id, user_id = row[0], row[1]
    try:
        await bot.send_message(user_id, f"💬 <b>Депутат ответил на ваше обращение №{appeal_id}:</b>\n\n{message.text}", parse_mode="HTML")
        update_status(appeal_id, "Отвечено")
        await message.answer(f"✅ Ответ на №{appeal_id} отправлен.")
    except Exception as e:
        await message.answer(f"❌ Ошибка: {e}")

@dp.message(Command("id"))
async def get_id(message: types.Message):
    await message.answer(f"Ваш Telegram ID: <code>{message.from_user.id}</code>", parse_mode="HTML")

@dp.message(Command("admin"))
async def admin_help(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("Этот раздел только для депутата.")
        return
    await message.answer(
        "👨‍💼 Панель депутата:\n\n"
        "1. Когда придет обращение — придет карточка\n"
        "2. Чтобы ответить: нажмите «💬 Ответить» ИЛИ сделайте Reply на карточку и напишите текст\n"
        "3. Кнопки «В работу» / «Решено» меняют статус и уведомляют жителя\n\n"
        "Команды:\n"
        "/id — узнать свой ID\n"
        "/all — список последних обращений"
    )

@dp.message(Command("all"))
async def admin_all(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    conn = sqlite3.connect(DB)
    cur = conn.cursor()
    cur.execute("SELECT id, fio, topic, status FROM appeals ORDER BY id DESC LIMIT 15")
    rows = cur.fetchall()
    conn.close()
    txt = "📋 Последние обращения:\n\n"
    for r in rows:
        txt += f"№{r[0]} | {r[1]} | {r[2]} | {r[3]}\n"
    await message.answer(txt)

async def _health(request):
    return web.Response(text="OK")

async def _run_health_server():
    app = web.Application()
    app.router.add_get("/", _health)
    app.router.add_get("/health", _health)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "10000"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Health server on {port}")
    while True:
        await asyncio.sleep(3600)

# ---------- БУДИЛЬНИК / KEEP-ALIVE: пинг каждые 5 минут, чтобы Render не усыпил бота ----------
async def _self_ping_loop():
    # Render сам даёт адрес сервиса в RENDER_EXTERNAL_URL, например https://bot-deputat.onrender.com
    # Если его нет - можно задать свой в Environment: SELF_URL = https://твой-адрес.onrender.com
    base = os.getenv("SELF_URL") or os.getenv("RENDER_EXTERNAL_URL") or ""
    base = base.rstrip("/")
    if not base:
        print("SELF_PING: нет SELF_URL / RENDER_EXTERNAL_URL - будильник выключен, бот может засыпать")
        return
    url = base + "/health"
    print(f"SELF_PING: будильник включён, пинг {url} каждые 5 минут")
    await asyncio.sleep(10)  # дать health-серверу подняться
    while True:
        try:
            async with ClientSession() as session:
                async with session.get(url, timeout=10) as resp:
                    print(f"SELF_PING: {url} -> {resp.status}")
        except Exception as e:
            print(f"SELF_PING: ошибка: {e}")
        await asyncio.sleep(300)  # 300 секунд = 5 минут

async def main():
    init_db()
    print("Бот запущен...")
    await asyncio.gather(dp.start_polling(bot), _run_health_server(), _self_ping_loop())

if __name__ == "__main__":
    asyncio.run(main())
