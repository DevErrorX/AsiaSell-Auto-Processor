import requests
import user_agent
import uuid
import hashlib
import json
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import threading
import time
from datetime import datetime, timedelta
import sqlite3
import os
import logging
from moduleDev import register_account
BOT_TOKEN =""
PAYMENT_NUMBER = None
SERVICE_COST = None
TAX = 350
PAYMENT_TIMEOUT = 120 
YOUR_ADMIN_USER_ID = 6931134235
bot = telebot.TeleBot(BOT_TOKEN)

admin_registration_state = {}

def init_db():
    conn = sqlite3.connect('payments.db', check_same_thread=False)
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            registered_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS payments (
            payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            amount INTEGER,
            old_balance REAL,
            expected_increase INTEGER,
            status TEXT DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            completed_at DATETIME,
            FOREIGN KEY (user_id) REFERENCES users (user_id)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS balance_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            balance REAL,
            recorded_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS admin_account (
            id INTEGER PRIMARY KEY,
            phone_number TEXT,
            access_token TEXT,
            registered_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY,
            service_cost INTEGER,
            tax INTEGER,
            payment_number TEXT,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()

init_db()

def get_db_connection():
    return sqlite3.connect('payments.db', check_same_thread=False)

def save_user(user_id, username, first_name, last_name):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO users (user_id, username, first_name, last_name)
        VALUES (?, ?, ?, ?)
    ''', (user_id, username, first_name, last_name))
    conn.commit()
    conn.close()

def create_payment(user_id, amount, old_balance, expected_increase):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO payments (user_id, amount, old_balance, expected_increase)
        VALUES (?, ?, ?, ?)
    ''', (user_id, amount, old_balance, expected_increase))
    payment_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return payment_id

def update_payment_status(payment_id, status):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE payments 
        SET status = ?, completed_at = CURRENT_TIMESTAMP 
        WHERE payment_id = ?
    ''', (status, payment_id))
    conn.commit()
    conn.close()

def save_balance_snapshot(user_id, balance):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO balance_history (user_id, balance)
        VALUES (?, ?)
    ''', (user_id, balance))
    conn.commit()
    conn.close()

def get_last_balance(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT balance FROM balance_history 
        WHERE user_id = ? 
        ORDER BY recorded_at DESC 
        LIMIT 1
    ''', (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

def is_account_registered():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT COUNT(*) FROM admin_account')
    result = cursor.fetchone()[0]
    conn.close()
    return result > 0

def get_admin_access_token():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT access_token FROM admin_account LIMIT 1')
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

def save_admin_account(phone_number, access_token):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO admin_account (id, phone_number, access_token, updated_at)
        VALUES (1, ?, ?, CURRENT_TIMESTAMP)
    ''', (phone_number, access_token))
    conn.commit()
    conn.close()

def get_admin_phone():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT phone_number FROM admin_account LIMIT 1')
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

def save_settings(service_cost):
    global SERVICE_COST, TAX
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO settings (id, service_cost, tax, payment_number, updated_at)
        VALUES (1, ?, ?, NULL, CURRENT_TIMESTAMP)
    ''', (service_cost, TAX))
    conn.commit()
    conn.close()
    
    SERVICE_COST = service_cost

def load_settings():
    global SERVICE_COST, TAX, PAYMENT_NUMBER
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT service_cost FROM settings LIMIT 1')
    result = cursor.fetchone()
    conn.close()
    
    if result:
        SERVICE_COST = result[0]
    
    phone = get_admin_phone()
    if phone:
        PAYMENT_NUMBER = phone
    
    return SERVICE_COST is not None

session = requests.Session()

def generate_device_id():
    raw = str(uuid.uuid4()).encode()
    return hashlib.md5(raw).hexdigest()

DEVICE_ID = generate_device_id()
USER_AGENT = user_agent.generate_user_agent()

def get_headers():
    return {
        "Accept": "*/*",
        "Accept-Language": "en-US,en;q=0.9",
        "Connection": "keep-alive",
        "DeviceId": DEVICE_ID,
        "User-Agent": USER_AGENT,
        "Referer": "https://www.asiacell.com/en/personal/my-account/login",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    }

def get_account_balance(access_token):
    try:
        headers = get_headers()
        headers["Authorization"] = f"Bearer {access_token}"
        
        response = session.get(
            "https://www.asiacell.com/api/v1/profile",
            headers=headers,
            params={"lang": "en"},
            timeout=10
        )
        response.raise_for_status()
        try:
            res = response.json()
        except ValueError:
            logging.error("Invalid JSON response when fetching balance")
            return None

        if res.get("success"):
            account_data = res.get("data", {}) or {}
            bodies = account_data.get("bodies", []) or []
            
            for body in bodies:
                body_type = body.get("type")
                title = str(body.get("title", "") or "")
                if body_type == "balance" and "PREPAID BALANCE" in title.upper():
                    balance_items = body.get("items", []) or []
                    if balance_items:
                        balance_value = balance_items[0].get("value")
                        if balance_value is None:
                            continue
                        balance_str = str(balance_value)
                        import re
                        m = re.search(r"[\d,]+(?:\.\d+)?", balance_str)
                        if m:
                            num = m.group(0).replace(",", "")
                            try:
                                balance_numeric = float(num)
                                return balance_numeric
                            except ValueError:
                                continue
            
            logging.error("Prepaid balance not found in response")
            return None
            
    except Exception as e:
        logging.error(f"Error getting balance: {e}")
        return None
    
    return None

def load_access_token():
    token = get_admin_access_token()
    if token:
        return token
    return None

def verify_payment(user_id, old_balance):
    access_token = load_access_token()
    if not access_token:
        logging.error("verify_payment: no access token available")
        return False, "رمز الوصول غير متاح"

    current_balance = get_account_balance(access_token)
    if current_balance is None:
        logging.error("verify_payment: could not fetch current balance")
        return False, "لا يمكن جلب الرصيد الحالي"

    try:
        logging.info(
            f"verify_payment: old_balance={old_balance}, current_balance={current_balance}, "
            f"service_cost={SERVICE_COST}, tax={TAX}"
        )
    except Exception:
        pass

    try:
        old_val = float(old_balance)
        new_val = float(current_balance)
    except (TypeError, ValueError):
        logging.error(f"verify_payment: invalid balance values old={old_balance}, current={current_balance}")
        return False, "خطأ في قراءة الرصيد من الشركة"

    increase_raw = new_val - old_val
    increase = int(round(increase_raw))
    required_raw = (SERVICE_COST or 0)
    required_amount = int(round(required_raw))

    logging.info(
        f"verify_payment: increase_raw={increase_raw}, increase_int={increase}, required={required_amount}"
    )

    if abs(increase) < 1:
        return False, "لم يتم اكتشاف دفع - الرصيد لم يتغير"

    if increase + 1 >= required_amount:
        save_balance_snapshot(user_id, new_val)
        return True, f"تم التحقق من الدفع! المبلغ المستلم: {increase} دينار عراقي"
    else:
        return False, f"دفع غير كافي. المتوقع: {required_amount} دينار عراقي، المستلم: {increase} دينار عراقي"

@bot.message_handler(commands=['start'])
def send_welcome(message):
    user_id = message.from_user.id
    username = message.from_user.username
    first_name = message.from_user.first_name
    last_name = message.from_user.last_name
    
    save_user(user_id, username, first_name, last_name)
    
    if not is_account_registered():
        bot.send_message(message.chat.id, "❌ لا يمكن استخدام البوت حالياً. يجب تسجيل الحساب أولاً.\n\n"
                         "يرجى التواصل مع المسؤول.")
        return
    
    markup = InlineKeyboardMarkup()
    markup.row_width = 1
    markup.add(
        InlineKeyboardButton("💰 معلومات الدفع", callback_data="payment_info"),
        InlineKeyboardButton("ℹ️ حالة الحساب", callback_data="account_status"),
        InlineKeyboardButton("🆘 مساعدة", callback_data="help")
    )
    
    welcome_text = f"""
👋 مرحبا بك *{first_name}*!

أنا بوت خدمات الدفع في آسيا سيل. إليك ما يمكنني فعله:

• معالجة الدفعات لخدمات البوت
• التحقق من التحويلات تلقائياً
• فحص حالة حسابك

اختر خيارًا أدناه للبدء!
    """
    
    bot.send_message(message.chat.id, welcome_text, 
                    parse_mode='Markdown', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "payment_info")
def payment_info(call):
    markup = InlineKeyboardMarkup()
    markup.row_width = 2
    markup.add(
        InlineKeyboardButton("✅ نعم، تابع", callback_data="confirm_payment"),
        InlineKeyboardButton("🔙 رجوع", callback_data="main_menu")
    )
    
    total_amount = SERVICE_COST + TAX if SERVICE_COST else TAX
    PAYMENT_NUMBER = get_admin_phone() 
    payment_text = f"""
    💳 *معلومات الدفع*

    📝 *الخدمة:* خدمات البوت
    📞 *الرقم:* `{PAYMENT_NUMBER}`
    💰 *التكلفة:* {SERVICE_COST} دينار عراقي
    📋 *الضريبة:* {TAX} دينار عراقي
    💵 *المبلغ الإجمالي:* `{total_amount}` دينار عراقي

    ⏰ سيكون لديك *دقيقتان* لإكمال التحويل بعد التأكيد.

    هل تريد المتابعة بالدفع؟
    """
    
    bot.edit_message_text(payment_text, call.message.chat.id, call.message.message_id,
                         parse_mode='Markdown', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "confirm_payment")
def confirm_payment(call):
    user_id = call.from_user.id
    access_token = load_access_token()
    
    if not access_token:
        bot.answer_callback_query(call.id, "❌ الخدمة غير متاحة حالياً")
        return
    
    old_balance = get_account_balance(access_token)
    if old_balance is None:
        bot.answer_callback_query(call.id, "❌ لا يمكن التحقق من الرصيد الآن")
        return
    
    save_balance_snapshot(user_id, old_balance)
    
    total_amount = SERVICE_COST + TAX if SERVICE_COST else TAX
    payment_id = create_payment(user_id, total_amount, old_balance, total_amount)
    
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("✅ تم التحويل", callback_data=f"verify_{payment_id}"))
    
    payment_instructions = f"""
    ⏰ *تعليمات الدفع*

    لديك *دقيقتان* لتحويل:

    `{total_amount}` دينار عراقي

    إلى هذا الرقم:

    `{PAYMENT_NUMBER}`

    📱 *الخطوات:*
    1. افتح تطبيق آسيا سيل موني
    2. أرسل بالضبط `{total_amount}` دينار عراقي إلى `{PAYMENT_NUMBER}`
    3. انقر على *'تم التحويل'* أدناه عند الانتهاء

    ⚠️ *مهم:*
    - حول بالضبط `{total_amount}` دينار عراقي
    - أكمل في غضون دقيقتين
    - لا تغلق هذه الدردشة
    """
    
    bot.edit_message_text(payment_instructions, call.message.chat.id, call.message.message_id,
                         parse_mode='Markdown', reply_markup=markup)
    
    threading.Thread(target=payment_timeout, args=(user_id, payment_id, call.message.message_id)).start()

@bot.callback_query_handler(func=lambda call: call.data.startswith("verify_"))
def verify_transfer(call):
    payment_id = int(call.data.split("_")[1])
    user_id = call.from_user.id
    
    bot.answer_callback_query(call.id, "🔍 جاري التحقق من الدفع...")
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT old_balance FROM payments WHERE payment_id = ?', (payment_id,))
    result = cursor.fetchone()
    conn.close()
    
    if not result:
        bot.edit_message_text("❌ سجل الدفع غير موجود", call.message.chat.id, call.message.message_id)
        return
    
    old_balance = result[0]
    
    success, message = verify_payment(user_id, old_balance)
    
    if success:
        update_payment_status(payment_id, "completed")
        
        success_text = f"""
✅ *الدفع ناجح!*

{message}

🎉 شكراً لاشتراكك في خدمات البوت!

تم تفعيل حسابك بنجاح.
        """
        
        bot.edit_message_text(success_text, call.message.chat.id, call.message.message_id,
                             parse_mode='Markdown')
    else:
        update_payment_status(payment_id, "failed")
        
        failed_text = f"""
❌ *فشل التحقق من الدفع*

{message}

💡 يرجى المحاولة مرة أخرى أو الاتصال بالدعم إذا كنت تعتقد أن هذا خطأ.
        """
        
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🔄 حاول مرة أخرى", callback_data="payment_info"))
        
        bot.edit_message_text(failed_text, call.message.chat.id, call.message.message_id,
                             parse_mode='Markdown', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "account_status")
def account_status(call):
    access_token = load_access_token()
    
    if not access_token:
        bot.answer_callback_query(call.id, "❌ الخدمة غير متاحة حالياً")
        return
    
    balance = get_account_balance(access_token)
    
    if balance is not None:
        total_amount = SERVICE_COST + TAX if SERVICE_COST else TAX
        status_text = f"""
📊 *حالة الحساب*

💳 *الرصيد الحالي:* `{balance}` دينار عراقي
🔢 *رقم الدفع:* `{PAYMENT_NUMBER}`
💰 *تكلفة الخدمة:* `{total_amount}` دينار عراقي

آخر تحديث: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        """
    else:
        status_text = "❌ لا يمكن جلب رصيد الحساب في الوقت الحالي"
    
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔙 رجوع", callback_data="main_menu"))
    
    bot.edit_message_text(status_text, call.message.chat.id, call.message.message_id,
                         parse_mode='Markdown', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "help")
def help_menu(call):
    help_text = """
🆘 *مركز المساعدة*

*كيفية الدفع:*
1. انقر على 'معلومات الدفع'
2. أكد المبلغ
3. حول بالضبط المبلغ المعروض
4. انقر على 'تم التحويل'
5. انتظر التحقق التلقائي

*المشاكل الشائعة:*
• تأكد من تحويل المبلغ الدقيق المطلوب
• أكمل في غضون دقيقتين
• اترك هذه الدردشة مفتوحة أثناء العملية

*هل تحتاج إلى مساعدة إضافية؟*
اتصل بالدعم: @your_support_username
    """
    
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔙 رجوع", callback_data="main_menu"))
    
    bot.edit_message_text(help_text, call.message.chat.id, call.message.message_id,
                         parse_mode='Markdown', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "main_menu")
def main_menu(call):
    send_welcome(call.message)

def payment_timeout(user_id, payment_id, message_id):
    time.sleep(PAYMENT_TIMEOUT)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT status FROM payments WHERE payment_id = ?', (payment_id,))
    result = cursor.fetchone()
    conn.close()
    
    if result and result[0] == 'pending':
        update_payment_status(payment_id, "timeout")
        
        timeout_text = """
⏰ *انتهت مهلة الدفع*

انتهت فترة الدفع لمدة دقيقتين.

إذا كنت تريد الاشتراك، يرجى بدء العملية مرة أخرى.
        """
        
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("🔄 حاول مرة أخرى", callback_data="payment_info"))
        
        try:
            bot.edit_message_text(timeout_text, user_id, message_id,
                                 parse_mode='Markdown', reply_markup=markup)
        except:
            pass

@bot.message_handler(commands=['admin'])
def admin_panel(message):
    if message.from_user.id != YOUR_ADMIN_USER_ID:
        bot.send_message(message.chat.id, "❌ ليس لديك صلاحيات للوصول إلى هذا الأمر.")
        return
    
    markup = InlineKeyboardMarkup()
    markup.row_width = 2
    markup.add(
        InlineKeyboardButton("📝 تسجيل حساب", callback_data="admin_register_account"),
        InlineKeyboardButton("👤 حسابي", callback_data="admin_my_account"),
        InlineKeyboardButton("💰 تعيين السعر", callback_data="admin_set_price"),
        InlineKeyboardButton("⚙️ الإعدادات", callback_data="admin_settings")
    )
    
    admin_text = """👑 *لوحة المسؤول*

اختر خيارًا:
    """
    
    bot.send_message(message.chat.id, admin_text, parse_mode='Markdown', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "admin_register_account")
def admin_register_account(call):
    if call.from_user.id != YOUR_ADMIN_USER_ID:
        bot.answer_callback_query(call.id, "❌ ليس لديك صلاحيات")
        return
    
    admin_registration_state[YOUR_ADMIN_USER_ID] = {'step': 'phone'}
    
    msg = bot.send_message(call.message.chat.id, 
                          "📱 يرجى إدخال رقم الهاتف (مثال: 0770XXXXXXX):")
    bot.register_next_step_handler(msg, handle_admin_phone_input)

def handle_admin_phone_input(message):
    if message.from_user.id != YOUR_ADMIN_USER_ID:
        return
    
    phone = message.text.strip()
    if not phone:
        msg = bot.send_message(message.chat.id, "❌ رقم هاتف غير صحيح. حاول مرة أخرى:")
        bot.register_next_step_handler(msg, handle_admin_phone_input)
        return
    
    admin_registration_state[YOUR_ADMIN_USER_ID]['phone'] = phone
    admin_registration_state[YOUR_ADMIN_USER_ID]['step'] = 'code'
    
    msg = bot.send_message(message.chat.id, 
                          "⏳ جاري تحضير عملية التسجيل...\nيرجى الانتظار...")
    
    try:
        result = register_account(phone)
        if result:
            admin_registration_state[YOUR_ADMIN_USER_ID]['pid'] = result['pid']
            admin_registration_state[YOUR_ADMIN_USER_ID]['captcha_code'] = result['captcha_code']
            
            bot.edit_message_text(
                "✅ تم تحضير عملية التسجيل.\n\n📨 يرجى إدخال الكود المستلم عبر الرسائل النصية:",
                message.chat.id, msg.message_id
            )
            
            msg = bot.send_message(message.chat.id, "أدخل الكود:")
            bot.register_next_step_handler(msg, handle_admin_otp_input)
        else:
            bot.edit_message_text(
                "❌ فشل التحضير. يرجى المحاولة لاحقاً.",
                message.chat.id, msg.message_id
            )
    except Exception as e:
        logging.error(f"Error in admin registration: {e}")
        bot.edit_message_text(
            f"❌ حدث خطأ: {str(e)}",
            message.chat.id, msg.message_id
        )

def handle_admin_otp_input(message):
    if message.from_user.id != YOUR_ADMIN_USER_ID:
        return
    
    otp = message.text.strip()
    if not otp:
        msg = bot.send_message(message.chat.id, "❌ كود غير صحيح. حاول مرة أخرى:")
        bot.register_next_step_handler(msg, handle_admin_otp_input)
        return
    
    msg = bot.send_message(message.chat.id, "⏳ جاري التحقق من الكود...")
    
    try:
        state = admin_registration_state.get(YOUR_ADMIN_USER_ID, {})
        pid = state.get('pid')
        phone = state.get('phone')
        
        if not pid or not phone:
            bot.edit_message_text(
                "❌ خطأ: بيانات الجلسة غير صحيحة.",
                message.chat.id, msg.message_id
            )
            return
        
        access_token = verify_admin_otp(pid, otp)
        
        if access_token:
            save_admin_account(phone, access_token)
            
            bot.edit_message_text(
                "✅ تم التسجيل بنجاح!\n\nالحساب جاهز الآن ويمكن استخدام البوت.",
                message.chat.id, msg.message_id
            )
            
            admin_registration_state.pop(YOUR_ADMIN_USER_ID, None)
        else:
            bot.edit_message_text(
                "❌ فشل التحقق من الكود. يرجى المحاولة مرة أخرى.",
                message.chat.id, msg.message_id
            )
    except Exception as e:
        logging.error(f"Error verifying OTP: {e}")
        bot.edit_message_text(
            f"❌ حدث خطأ: {str(e)}",
            message.chat.id, msg.message_id
        )

@bot.callback_query_handler(func=lambda call: call.data == "admin_my_account")
def admin_my_account(call):
    if call.from_user.id != YOUR_ADMIN_USER_ID:
        bot.answer_callback_query(call.id, "❌ ليس لديك صلاحيات")
        return
    
    if not is_account_registered():
        bot.edit_message_text(
            "❌ لم يتم تسجيل أي حساب بعد.\n\nيرجى تسجيل حساب أولاً من خلال 'تسجيل حساب'.",
            call.message.chat.id, call.message.message_id
        )
        return
    
    phone = get_admin_phone()
    access_token = load_access_token()
    
    status_text = "🔗 *حالة الاتصال:* ✅ متصل\n"
    
    if access_token:
        balance = get_account_balance(access_token)
        if balance is not None:
            status_text += f"💳 *الرصيد:* `{balance}` دينار عراقي\n"
        else:
            status_text += "❌ لا يمكن جلب الرصيد\n"
    else:
        status_text = "🔗 *حالة الاتصال:* ❌ غير متصل\n"
    
    status_text += f"📱 *رقم الحساب:* `{phone}`\n\n"
    status_text += "آخر تحديث: " + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔙 رجوع", callback_data="admin_panel_back"))
    
    bot.edit_message_text(status_text, call.message.chat.id, call.message.message_id,
                         parse_mode='Markdown', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "admin_set_price")
def admin_set_price(call):
    if call.from_user.id != YOUR_ADMIN_USER_ID:
        bot.answer_callback_query(call.id, "❌ ليس لديك صلاحيات")
        return
    
    if not is_account_registered():
        bot.edit_message_text(
            "❌ يجب تسجيل حساب أولاً لتحديث السعر.",
            call.message.chat.id, call.message.message_id
        )
        return
    
    admin_registration_state[YOUR_ADMIN_USER_ID] = {'step': 'set_price'}
    
    current_price = SERVICE_COST if SERVICE_COST else 0
    current_number = get_admin_phone() if is_account_registered() else "غير محدد"
    
    msg_text = f"""💰 *تعيين سعر الخدمة*

*الإعدادات الحالية:*
• سعر الخدمة: `{current_price}` دينار
• الضريبة: `{TAX}` دينار (ثابتة)
• رقم الدفع: `{current_number}` (من الحساب المسجل)

أدخل سعر الخدمة الجديد (دينار عراقي):
    """
    
    msg = bot.edit_message_text(msg_text, call.message.chat.id, call.message.message_id,
                               parse_mode='Markdown')
    bot.register_next_step_handler(msg, handle_set_service_cost)

def handle_set_service_cost(message):
    if message.from_user.id != YOUR_ADMIN_USER_ID:
        return
    
    try:
        service_cost = int(message.text.strip())
        if service_cost < 0:
            msg = bot.send_message(message.chat.id, "❌ السعر لا يمكن أن يكون سالباً. أدخل قيمة صحيحة:")
            bot.register_next_step_handler(msg, handle_set_service_cost)
            return
        
        save_settings(service_cost)
        
        payment_number = get_admin_phone()
        total = service_cost + TAX
        
        success_text = f"""✅ *تم حفظ السعر بنجاح!*

*الإعدادات الجديدة:*
• سعر الخدمة: `{service_cost}` دينار
• الضريبة: `{TAX}` دينار (ثابتة)
• المبلغ الإجمالي: `{total}` دينار
• رقم الدفع: `{payment_number}`
        """
        
        bot.send_message(message.chat.id, success_text, parse_mode='Markdown')
        
        admin_registration_state.pop(YOUR_ADMIN_USER_ID, None)
    except ValueError:
        msg = bot.send_message(message.chat.id, "❌ يرجى إدخال رقم صحيح:")
        bot.register_next_step_handler(msg, handle_set_service_cost)
    except Exception as e:
        logging.error(f"Error saving settings: {e}")
        bot.send_message(message.chat.id, f"❌ حدث خطأ: {str(e)}")

@bot.callback_query_handler(func=lambda call: call.data == "admin_settings")
def admin_settings(call):
    if call.from_user.id != YOUR_ADMIN_USER_ID:
        bot.answer_callback_query(call.id, "❌ ليس لديك صلاحيات")
        return
    
    current_price = SERVICE_COST if SERVICE_COST else 0
    current_number = get_admin_phone() if is_account_registered() else "غير محدد"
    total = (SERVICE_COST or 0) + TAX
    
    settings_text = f"""⚙️ *الإعدادات الحالية*

• سعر الخدمة: `{current_price}` دينار
• الضريبة: `{TAX}` دينار (ثابتة)
• المبلغ الإجمالي: `{total}` دينار
• رقم الدفع: `{current_number}`
    """
    
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("🔙 رجوع", callback_data="admin_panel_back"))
    
    bot.edit_message_text(settings_text, call.message.chat.id, call.message.message_id,
                         parse_mode='Markdown', reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == "admin_panel_back")
def admin_panel_back(call):
    if call.from_user.id != YOUR_ADMIN_USER_ID:
        return
    
    markup = InlineKeyboardMarkup()
    markup.row_width = 2
    markup.add(
        InlineKeyboardButton("📝 تسجيل حساب", callback_data="admin_register_account"),
        InlineKeyboardButton("👤 حسابي", callback_data="admin_my_account"),
        InlineKeyboardButton("💰 تعيين السعر", callback_data="admin_set_price"),
        InlineKeyboardButton("⚙️ الإعدادات", callback_data="admin_settings")
    )
    
    admin_text = """👑 *لوحة المسؤول*

اختر خيارًا:
    """
    
    bot.edit_message_text(admin_text, call.message.chat.id, call.message.message_id,
                         parse_mode='Markdown', reply_markup=markup)

def verify_admin_otp(pid, otp_code):
    from moduleDev import step6_verifyOTP as mod_step6_verifyOTP
    return mod_step6_verifyOTP(pid, otp_code)

@bot.message_handler(commands=['balance'])
def check_balance_admin(message):
    if message.from_user.id != YOUR_ADMIN_USER_ID:
        return
    
    access_token = load_access_token()
    balance = get_account_balance(access_token) if access_token else None
    
    if balance is not None:
        bot.send_message(message.chat.id, f"💳 الرصيد الحالي: `{balance}` دينار عراقي", parse_mode='Markdown')
    else:
        bot.send_message(message.chat.id, "❌ لا يمكن جلب الرصيد")

@bot.message_handler(func=lambda message: True)
def handle_other_messages(message):
    bot.reply_to(message, "❓ لا أفهم هذا الأمر. يرجى استخدام /start لرؤية الخيارات المتاحة.")

if __name__ == "__main__":
    print("🤖 البوت قيد التشغيل...")
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('bot.log'),
            logging.StreamHandler()
        ]
    )
    
    load_settings()
    
    try:
        bot.infinity_polling()
    except Exception as e:
        logging.error(f"Bot crashed: {e}")
