import os
import asyncio
import sqlite3
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

BOT_TOKEN = "8951140524:AAH_L5VEw2wtz7072bnRITusD3FQIobkf0o"
ADMIN_ID = 5111257429

# Если Telegram не доступен без VPN, раскомментируй три строки ниже
# и вставь свой прокси:
# from aiogram.client.session.aiohttp import AiohttpSession
# session = AiohttpSession(proxy="socks5://IP:ПОРТ")
# bot = Bot(token=BOT_TOKEN, session=session)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

conn = sqlite3.connect("shop.db")
cur = conn.cursor()
cur.execute("""CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT, price INTEGER, code TEXT, sold INTEGER DEFAULT 0
)""")
cur.execute("""CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER, item_id INTEGER, status TEXT DEFAULT 'pending'
)""")
conn.commit()

class AddItem(StatesGroup):
    name = State()
    price = State()
    code = State()

def main_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🛒 Каталог", callback_data="catalog")],
        [InlineKeyboardButton(text="📦 Мои покупки", callback_data="my")],
    ])

@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("Привет. Здесь можно купить товар и получить код сразу после оплаты.", reply_markup=main_kb())

@dp.message(Command("admin"))
async def admin(m: Message):
    if m.from_user.id != ADMIN_ID:
        return
    await m.answer("Админ-панель:\n/add — добавить товар\n/list — список товаров\n/orders — заказы")

@dp.message(Command("add"))
async def add_start(m: Message, state: FSMContext):
    if m.from_user.id != ADMIN_ID:
        return
    await state.set_state(AddItem.name)
    await m.answer("Название товара:")

@dp.message(AddItem.name)
async def add_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text)
    await state.set_state(AddItem.price)
    await m.answer("Цена в рублях:")

@dp.message(AddItem.price)
async def add_price(m: Message, state: FSMContext):
    await state.update_data(price=int(m.text))
    await state.set_state(AddItem.code)
    await m.answer("Код/ссылка/данные товара:")

@dp.message(AddItem.code)
async def add_code(m: Message, state: FSMContext):
    data = await state.get_data()
    cur.execute("INSERT INTO items (name, price, code) VALUES (?, ?, ?)",
                (data["name"], data["price"], m.text))
    conn.commit()
    await state.clear()
    await m.answer(f"Товар «{data['name']}» добавлен.")

@dp.message(Command("list"))
async def list_items(m: Message):
    if m.from_user.id != ADMIN_ID:
        return
    cur.execute("SELECT id, name, price, sold FROM items")
    rows = cur.fetchall()
    text = "\n".join(f"#{r[0]} {r[1]} — {r[2]}₽ (продано: {r[3]})" for r in rows) or "Пусто."
    await m.answer(text)

@dp.callback_query(F.data == "catalog")
async def catalog(c: CallbackQuery):
    cur.execute("SELECT id, name, price FROM items WHERE sold = 0")
    rows = cur.fetchall()
    if not rows:
        await c.message.answer("Каталог пуст.")
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{r[1]} — {r[2]}₽", callback_data=f"buy:{r[0]}")]
        for r in rows
    ])
    await c.message.answer("Выбери товар:", reply_markup=kb)

@dp.callback_query(F.data.startswith("buy:"))
async def buy(c: CallbackQuery):
    item_id = int(c.data.split(":")[1])
    cur.execute("SELECT name, price FROM items WHERE id = ? AND sold = 0", (item_id,))
    row = cur.fetchone()
    if not row:
        await c.message.answer("Товар уже продан.")
        return
    cur.execute("INSERT INTO orders (user_id, item_id) VALUES (?, ?)", (c.from_user.id, item_id))
    conn.commit()
    order_id = cur.lastrowid
    await c.message.answer(
        f"Товар: {row[0]}\nЦена: {row[1]}₽\n\n"
        f"Переведи {row[1]}₽ на карту 0000 0000 0000 0000 и напиши /pay {order_id} после оплаты."
    )

@dp.message(Command("pay"))
async def pay(m: Message):
    try:
        order_id = int(m.text.split()[1])
    except (IndexError, ValueError):
        await m.answer("Формат: /pay НОМЕР_ЗАКАЗА")
        return
    cur.execute("SELECT item_id FROM orders WHERE id = ? AND user_id = ? AND status = 'pending'",
                (order_id, m.from_user.id))
    row = cur.fetchone()
    if not row:
        await m.answer("Заказ не найден.")
        return
    cur.execute("UPDATE orders SET status = 'paid' WHERE id = ?", (order_id,))
    conn.commit()
    await m.answer("Заявка отправлена. Ожидай подтверждения.")
    await bot.send_message(ADMIN_ID,
        f"Заказ #{order_id} оплачен пользователем {m.from_user.id}.\nПодтверди: /confirm {order_id}")

@dp.message(Command("confirm"))
async def confirm(m: Message):
    if m.from_user.id != ADMIN_ID:
        return
    try:
        order_id = int(m.text.split()[1])
    except (IndexError, ValueError):
        await m.answer("Формат: /confirm НОМЕР_ЗАКАЗА")
        return
    cur.execute("SELECT user_id, item_id FROM orders WHERE id = ? AND status = 'paid'", (order_id,))
    row = cur.fetchone()
    if not row:
        await m.answer("Заказ не найден или не оплачен.")
        return
    user_id, item_id = row
    cur.execute("SELECT code FROM items WHERE id = ?", (item_id,))
    code = cur.fetchone()[0]
    cur.execute("UPDATE items SET sold = 1 WHERE id = ?", (item_id,))
    cur.execute("UPDATE orders SET status = 'done' WHERE id = ?", (order_id,))
    conn.commit()
    await bot.send_message(user_id, f"Оплата подтверждена. Твой товар:\n\n{code}")
    await m.answer(f"Заказ #{order_id} выдан.")

@dp.message(Command("orders"))
async def orders(m: Message):
    if m.from_user.id != ADMIN_ID:
        return
    cur.execute("SELECT id, user_id, item_id, status FROM orders ORDER BY id DESC LIMIT 20")
    rows = cur.fetchall()
    text = "\n".join(f"#{r[0]} user={r[1]} item={r[2]} {r[3]}" for r in rows) or "Пусто."
    await m.answer(text)

@dp.callback_query(F.data == "my")
async def my(c: CallbackQuery):
    cur.execute("SELECT o.id, i.name, o.status FROM orders o JOIN items i ON i.id = o.item_id WHERE o.user_id = ?",
                (c.from_user.id,))
    rows = cur.fetchall()
    text = "\n".join(f"#{r[0]} {r[1]} — {r[2]}" for r in rows) or "Покупок нет."
    await c.message.answer(text)

async def main():
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
