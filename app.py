from flask import Flask, request
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
import requests
import json
import time
import threading
from datetime import datetime, timedelta
import pytz
import os

# ================== CONFIG ==================
TOKEN = "8780200012:AAEdnxP0eLc5P8y6XX8-BuqvdFvQKuCvRMc"
SBER_API_KEY = "B1FCBbB46dB9d4BAB10d2cCd1b0FC6fbbAb46c"
GROUP_ID = -3636853598
ADMIN_ID = 5063665522
MOSCOW_TZ = pytz.timezone('Europe/Moscow')

# ================== APP ==================
app = Flask(__name__)

session = requests.Session()
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
retry = Retry(total=5, backoff_factor=1, status_forcelist=[500, 502, 503, 504])
adapter = HTTPAdapter(max_retries=retry)
session.mount('http://', adapter)
session.mount('https://', adapter)

bot = telebot.TeleBot(TOKEN, threaded=False)
bot.session = session

# ================== STORAGE ==================
user_states = {}
pending_operations = {}
processed_operations = set()

# ================== KEYBOARDS ==================
def get_action_keyboard(operation_id):
    kb = InlineKeyboardMarkup(row_width=2)
    kb.add(
        InlineKeyboardButton("✏️ Добавить описание", callback_data=f"add_desc_{operation_id}"),
        InlineKeyboardButton("❌ Пропустить", callback_data=f"skip_{operation_id}")
    )
    return kb

def get_skip_keyboard():
    kb = ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    kb.add(KeyboardButton("❌ Отмена"))
    return kb

# ================== SBER API SIMULATION ==================
def get_sber_operations():
    """
    ВРЕМЕННАЯ ЗАГЛУШКА для тестирования
    Замените на реальный API СберБизнеса
    """
    # Здесь должен быть реальный запрос к API
    # Пока возвращаем тестовые данные для проверки работы бота
    return []

# ================== HANDLERS ==================
@bot.message_handler(commands=['start', 'help'])
def start_command(message):
    if message.chat.id == ADMIN_ID:
        bot.reply_to(message, 
            "🤖 Бот отслеживания операций\n\n"
            "Команды:\n"
            "/check - Проверить операции (тест)\n"
            "/test - Тестовое сообщение"
        )

@bot.message_handler(commands=['test'])
def test_command(message):
    """Тестовая команда"""
    if message.chat.id == ADMIN_ID:
        test_op = {
            'id': f"test_{int(time.time())}",
            'type': "💸 Списание",
            'amount': 2086,
            'currency': "₽",
            'date': datetime.now(MOSCOW_TZ).strftime('%d.%m.%Y %H:%M'),
            'description': "Тестовый перевод"
        }
        
        pending_operations[test_op['id']] = test_op
        
        msg = f"{test_op['type']}\n"
        msg += f"💰 Сумма: {test_op['amount']} {test_op['currency']}\n"
        msg += f"📅 Дата: {test_op['date']}\n"
        msg += f"📄 Описание: {test_op['description']}\n\n"
        msg += "Выберите действие:"
        
        bot.send_message(
            message.chat.id,
            msg,
            reply_markup=get_action_keyboard(test_op['id']),
            parse_mode='HTML'
        )

@bot.message_handler(commands=['check'])
def check_operations(message):
    if message.chat.id != ADMIN_ID:
        bot.reply_to(message, "❌ Доступ запрещен")
        return
    
    operations = get_sber_operations()
    
    if not operations:
        bot.reply_to(message, "✅ Нет новых операций\n(API СберБизнеса пока не подключен)")
        return
    
    # Здесь будет обработка реальных операций
    pass

@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    try:
        data = call.data
        chat_id = call.message.chat.id
        message_id = call.message.message_id
        
        if data.startswith('add_desc_'):
            op_id = data.replace('add_desc_', '')
            if op_id in pending_operations:
                user_states[chat_id] = {
                    'state': 'waiting_description',
                    'operation_id': op_id
                }
                bot.edit_message_reply_markup(chat_id, message_id, reply_markup=None)
                bot.send_message(
                    chat_id,
                    "✏️ Введите описание расхода (например: молоко, сливки):",
                    reply_markup=get_skip_keyboard()
                )
                bot.answer_callback_query(call.id, "Введите описание")
        
        elif data.startswith('skip_'):
            op_id = data.replace('skip_', '')
            processed_operations.add(op_id)
            bot.edit_message_reply_markup(chat_id, message_id, reply_markup=None)
            bot.send_message(chat_id, "✅ Операция пропущена")
            bot.answer_callback_query(call.id, "Операция пропущена")
    
    except Exception as e:
        print(f"❌ Callback error: {e}")
        bot.answer_callback_query(call.id, "Ошибка")

@bot.message_handler(func=lambda message: True, content_types=['text'])
def handle_text(message):
    chat_id = message.chat.id
    text = message.text.strip()
    
    if chat_id in user_states and user_states[chat_id].get('state') == 'waiting_description':
        if text == '❌ Отмена':
            user_states.pop(chat_id, None)
            bot.send_message(chat_id, "❌ Операция отменена", reply_markup=ReplyKeyboardRemove())
            return
        
        op_id = user_states[chat_id]['operation_id']
        
        if op_id in pending_operations:
            op = pending_operations[op_id]
            op['custom_description'] = text
            processed_operations.add(op_id)
            
            # Формируем сообщение для группы
            group_message = f"💸 Расход: {op['amount']}₽\n📝 {text}"
            
            # Отправляем в группу
            try:
                bot.send_message(GROUP_ID, group_message)
                bot.send_message(
                    chat_id,
                    f"✅ Отправлено в группу:\n{group_message}",
                    reply_markup=ReplyKeyboardRemove()
                )
            except Exception as e:
                bot.send_message(
                    chat_id,
                    f"❌ Ошибка отправки в группу: {str(e)}",
                    reply_markup=ReplyKeyboardRemove()
                )
        
        user_states.pop(chat_id, None)
    else:
        if message.chat.id == ADMIN_ID:
            bot.reply_to(message, "Используйте /start для списка команд")

# ================== FLASK ROUTES ==================
@app.route('/')
def home():
    return "Bot is running! ✅"

@app.route('/webhook', methods=['POST'])
def webhook():
    try:
        json_string = request.get_data().decode('utf-8')
        update = telebot.types.Update.de_json(json_string)
        bot.process_new_updates([update])
    except Exception as e:
        print(f"Webhook error: {e}")
    return "OK", 200

# ================== STARTUP ==================
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"🚀 Запуск на порту {port}")
    app.run(host='0.0.0.0', port=port)