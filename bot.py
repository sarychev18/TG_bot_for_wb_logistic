# для чтения файла .env и получения токена (он в .env)
import os
import csv
import io

# Модуль os позволяет выполнять операции с файлами и директориями, получать
# информацию о файлах и папках (размер, права доступа, время модификации),
#  работать с переменными окружения, выполнять системные команды и
# запускать дочерние процессы.

# 2. Импортируем Bot и Dispatcher из aiogram
from aiogram import Bot, Dispatcher
from aiogram.types import BufferedInputFile
# Bot - основной класс для взаимодействия с Telegram API
# Dispatcher - обработчик входящих сообщений и команд
# Обязательно: без них бот не сможет работать

# 3. Импортируем Command - фильтр для обработки команд (/, /start)
from aiogram.filters import Command
# Обязательно: позволяет создавать команды типа /start, /help

# 4. Импортируем Message - тип сообщения от пользователя
from aiogram.types import Message
# Обязательно: определяет структуру входящих сообщений

# 5. Импортируем asyncio для асинхронной работы
import asyncio
# Обязательно: aiogram работает асинхронно, нужен для запуска

# 6. Импортируем load_dotenv из python-dotenv
from dotenv import load_dotenv
# Нужно для загрузки переменных из .env файла
# Безопасно: токены не хранятся в коде
# Обязательно для production, рекомендую для разработки

from wb_client import WBClient
import logging

# 7. Загружаем переменные окружения из .env файла
# Конфигурация загружена через config.py
# Файл .env должен быть в той же папке что и bot.py
# Если файла нет - не будет ошибки, просто не загрузится ничего

# 8. Получаем токен бота из переменных окружения
from config import TELEGRAM_BOT_TOKEN, WB_API_KEY
BOT_TOKEN = TELEGRAM_BOT_TOKEN
# os.getenv() ищет переменную "TELEGRAM_BOT_TOKEN" в окружении
# Возвращает значение (строку) или None если переменной нет
# Критически важно: если токен None - бот не запустится

# 9. Проверяем что токен получен
if not BOT_TOKEN:
    raise ValueError("Токен бота не найден! Проверь .env файл")
# Защита от запуска без токена
# Вызовет ошибку с понятным сообщением
# Обязательно: без токена бот не сможет подключиться к Telegram

# 10. Создаем экземпляр бота
bot = Bot(token=BOT_TOKEN)
# Bot - основной класс aiogram для работы с Telegram API
# token=BOT_TOKEN - передаем токен полученный из .env
# Теперь bot умеет отправлять сообщения, фото и т.д.
# Обязательно: без этого объект нельзя создать

# 11. Создаем диспетчер
dp = Dispatcher()
# Dispatcher - обработчик входящих сообщений
# Регистрирует команды (/start, /help) и их обработчики
# Маршрутизирует сообщения к нужной функции
# Обязательно: без диспетчера бот не будет реагировать на сообщения

# 12. Определяем функцию-обработчик команды /start
async def cmd_start(message: Message) -> None:
    """
    Обработчик команды /start
    Вызывается когда пользователь отправляет /start
    """
    # message: Message - объект с информацией о сообщении
    # содержит: текст, id пользователя, имя, дату и т.д.
    # async def - асинхронная функция, нужна для работы aiogram
    # -> None - функция ничего не возвращает (только отправляет сообщение)
    
    # 13. Отправляем приветственное сообщение
    await message.answer("Привет! Я бот для отслеживания остатков WB.")
    # message.answer() - метод для ответа на сообщение
    # await - ждет завершения асинхронной операции отправки
    # Отправляет сообщение в тот же чат, откуда пришло /start
    # Обязательно: без await сообщение не отправится

# Получаем WB API ключ из .env

if not WB_API_KEY:
    print("⚠️ Внимание: WB_API_KEY не найден в .env")

# Создаем клиент WB (даже если ключа нет)
wb_client = WBClient(WB_API_KEY) if WB_API_KEY else None

async def cmd_help(message: Message) -> None:
    """Обработчик команды /help"""
    help_text = (
        "📋 **Доступные команды:**\n\n"
        "/start — Приветствие\n"
        "/help — Это сообщение\n"
        "/stocks — Остатки товаров на складах WB (FBO)\n"
        "/export — Скачать отчёт в CSV (Excel)\n"
    )
    await message.answer(help_text)

dp.message.register(cmd_help, Command("help"))

# Кэш последних данных для /export
last_stocks_cache = {"data": None}

async def cmd_export(message: Message) -> None:
    """Обработчик команды /export — экспорт остатков в CSV"""
    if not last_stocks_cache["data"]:
        await message.answer("❌ Сначала выполните /stocks для получения данных")
        return

    stocks = last_stocks_cache["data"]

    if not stocks:
        await message.answer("📭 Нет данных об остатках")
        return

    try:
        # Группируем по артикулу
        by_article = {}
        total_stock = 0
        total_in_way = 0
        for item in stocks:
            key = item.get("vendorCode") or str(item.get("nmId", "?"))
            if key not in by_article:
                by_article[key] = {"stock": 0, "in_way": 0, "warehouses": 0, "name": item.get("name", "")}
            by_article[key]["stock"] += item["stock"]
            by_article[key]["in_way"] += item.get("inWayToClient", 0)
            by_article[key]["warehouses"] += 1
            total_stock += item["stock"]
            total_in_way += item.get("inWayToClient", 0)

        # Формируем CSV
        output = io.StringIO()
        writer = csv.writer(output, delimiter=";")
        writer.writerow(["Артикул", "Название", "Остаток", "В пути", "Складов"])
        
        sorted_articles = sorted(by_article.items(), key=lambda x: x[1]["stock"], reverse=True)
        for vendor_code, data in sorted_articles:
            writer.writerow([
                vendor_code,
                data["name"],
                data["stock"],
                data["in_way"],
                data["warehouses"]
            ])

        csv_bytes = output.getvalue().encode("utf-8-sig")
        csv_file = BufferedInputFile(csv_bytes, filename="stocks.csv")
        await message.answer_document(
            document=csv_file,
            caption=f"📦 Остатки FBO: {total_stock} шт. ({len(by_article)} позиций)"
        )

    except Exception as e:
        await message.answer(f"❌ Ошибка:\n{str(e)}")

dp.message.register(cmd_export, Command("export"))

async def cmd_stocks(message: Message) -> None:
    """
    Обработчик команды /stocks
    Показывает текущие остатки на WB
    """
    if not wb_client:
        await message.answer(
            "❌ WB API ключ не настроен.\n"
            "Добавь WB_API_KEY в .env файл."
        )
        return
    
    # Показываем что бот думает
    await message.answer("📊 Запрашиваю остатки с WB...")

    try:
        # Получаем данные от WB с названиями
        stocks = await wb_client.get_stocks_with_names()

        # Сохраняем в кэш для /export
        last_stocks_cache["data"] = stocks

        if not stocks:
            await message.answer("📭 Нет данных об остатках")
            return

        # Группируем по артикулу (vendorCode)
        by_article = {}
        total_stock = 0
        total_in_way = 0
        for item in stocks:
            key = item.get("vendorCode") or str(item.get("nmId", "?"))
            if key not in by_article:
                by_article[key] = {"stock": 0, "in_way": 0, "warehouses": 0, "name": item.get("name", "")}
            by_article[key]["stock"] += item["stock"]
            by_article[key]["in_way"] += item.get("inWayToClient", 0)
            by_article[key]["warehouses"] += 1
            total_stock += item["stock"]
            total_in_way += item.get("inWayToClient", 0)

        # Формируем ответ
        response = f"📦 **Остатки FBO на WB:**\n"
        response += f"📊 Всего: {total_stock} шт. (в пути: {total_in_way})\n"
        response += f"📋 Позиций: {len(by_article)}\n\n"

        # Сортируем по количеству
        sorted_articles = sorted(by_article.items(), key=lambda x: x[1]["stock"], reverse=True)

        for vendor_code, data in sorted_articles:
            emoji = "🟢" if data["stock"] > 0 else "🔴"
            response += f"{emoji} {vendor_code}: {data['stock']}\n"

        # Разбиваем на части если сообщение слишком длинное
        max_len = 4000
        if len(response) > max_len:
            parts = []
            current = ""
            for line in response.split("\n"):
                if len(current) + len(line) + 1 > max_len:
                    parts.append(current)
                    current = line
                else:
                    current += line + "\n"
            if current:
                parts.append(current)
            for i, part in enumerate(parts):
                await message.answer(part)
        else:
            await message.answer(response)
        
    except Exception as e:
        await message.answer(
            f"❌ Ошибка при запросе к WB API:\n"
            f"{str(e)}"
        )

# Регистрируем новую команду
dp.message.register(cmd_stocks, Command("stocks"))

# 14. Регистрируем команду /start в диспетчере
dp.message.register(cmd_start, Command("start"))
# dp.message.register() - связывает команду с функцией-обработчиком
# cmd_start - функция которую мы создали (обработчик)
# Command("start") - фильтр: реагирует ТОЛЬКО на команду /start
# Обязательно: без регистрации бот игнорирует команду

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# 15. Главная асинхронная функция для запуска бота
async def main() -> None:
    """
    Основная функция для запуска бота
    Выполняется при старте программы
    """
    # async def - асинхронная функция (как и все обработчики)
    # -> None - ничего не возвращает
    # Обязательно: точка входа в асинхронную часть программы
    
    # 16. Запускаем опрос (polling) Telegram сервера
    logger.info("🤖 Запуск бота...")
    
    # Получаем информацию о боте
    bot_info = await bot.get_me()
    logger.info(f"Бот: @{bot_info.username} (ID: {bot_info.id})")
    
    logger.info("✅ Бот запущен и слушает сообщения...")
    logger.info("Отправь /start в Telegram")
    
    await dp.start_polling(bot)
    # start_polling() - метод запуска бота в режиме опроса
    # bot - экземпляр бота который мы создали
    # await - ждем пока бот работает (фактически бесконечно)
    # Бот начинает проверять: есть ли новые сообщения?
    # Обязательно: без этого бот не будет слушать сообщения

# 17. Проверка что файл запущен напрямую, а не импортирован
if __name__ == "__main__":
    # __name__ - специальная переменная Python
    # "__main__" - если файл запущен напрямую (python bot.py)
    # Условие нужно чтобы код не выполнялся при импорте из другого файла
    
    # 18. Запускаем асинхронную функцию main()
    asyncio.run(main())
    # asyncio.run() - запускает асинхронную функцию в событийном цикле
    # main() - наша функция с запуском бота
    # Обязательно: точка входа в программу