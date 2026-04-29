#!/usr/bin/env python3
"""
ig_bot.py — Rizer Elite Bot for Instagram FRX Reporting
Features: SQLite DB, Subscription Keys, Admin Controls, Concurrency.
"""
import sys, os, asyncio, logging, sqlite3, string, random, re, json, time
from apscheduler.schedulers.asyncio import AsyncIOScheduler
# Global Scheduler
SCHEDULER = AsyncIOScheduler()


from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, ConversationHandler, filters
)
import warnings
from telegram.warnings import PTBUserWarning
warnings.filterwarnings("ignore", category=PTBUserWarning)

import frx_engine as FRX

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def clean_ig_username(text):
    """
    Cleans Instagram username from @, URLs, and extra spaces.
    Example: '@user' -> 'user', 'https://instagram.com/user/' -> 'user'
    """
    if not text: return ""
    text = text.strip()
    # Handle URLs
    if 'instagram.com/' in text:
        # Extract path after instagram.com/
        match = re.search(r'instagram\.com/([^/?]+)', text)
        if match: text = match.group(1)
    # Strip @ and illegal characters
    text = text.lstrip('@')
    # Final filter: alphanumeric, dots, underscores only
    text = re.sub(r'[^a-zA-Z0-9._]', '', text)
    return text

def get_user_settings(ctx):
    if 'settings' not in ctx.user_data:
        ctx.user_data['settings'] = {
            'reporting_time': '5_seconds',
            'cooldown_mode': 'medium',
            'speed_mode': 'balanced',
        }
    return ctx.user_data['settings']

def get_speed_settings(speed_mode):
    if speed_mode == "slow":
        return {'base_delay': random.randint(20, 30), 'report_delay': random.randint(5, 10), 'cooldown_multiplier': 1.5}
    elif speed_mode == "balanced":
        return {'base_delay': random.randint(10, 20), 'report_delay': random.randint(3, 7), 'cooldown_multiplier': 1.0}
    elif speed_mode == "fast":
        return {'base_delay': random.randint(3, 8), 'report_delay': random.randint(1, 3), 'cooldown_multiplier': 0.5}
    elif speed_mode == "extreme":
        return {'base_delay': random.randint(0, 2), 'report_delay': 0, 'cooldown_multiplier': 0.1}
    return {'base_delay': random.randint(10, 20), 'report_delay': random.randint(3, 7), 'cooldown_multiplier': 1.0}

def get_reporting_delay(delay_mode):
    if delay_mode == "instant": return 0
    elif delay_mode == "5_seconds": return 5
    elif delay_mode == "randomized": return random.randint(2, 10)
    return 5

def get_cooldown_time(cooldown_mode):
    if cooldown_mode == "off": return 0
    elif cooldown_mode == "medium": return random.randint(8, 15)
    return random.randint(5, 10)

def calculate_total_delay(sys_settings):
    spd = get_speed_settings(sys_settings['speed_mode'])
    total = spd['base_delay'] + get_reporting_delay(sys_settings['reporting_time']) + get_cooldown_time(sys_settings['cooldown_mode']) * spd['cooldown_multiplier']
    return max(0.1, total), spd
BOT_TOKEN = os.getenv('BOT_TOKEN', '8645710197:AAEpHdpu_ba9NUeyssE_dbUyp1_hZjloghs')
MASTER_ADMIN_ID = 8710357139  # <-- User's Admin ID

# ── Database Setup ────────────────────────────────────────────────────────
DB_FILE = 'bot_database.db'

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            expiry_date TIMESTAMP,
            language TEXT DEFAULT 'ar'
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS keys (
            key_text TEXT PRIMARY KEY,
            duration_days INTEGER,
            is_used BOOLEAN DEFAULT 0,
            used_by INTEGER,
            used_date TIMESTAMP
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS user_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            session_cookie TEXT,
            is_active BOOLEAN DEFAULT 1
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS welcome_message (
            id INTEGER PRIMARY KEY DEFAULT 1,
            text TEXT NOT NULL
        )
    ''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS combos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            combo_json TEXT NOT NULL
        )
    ''')
    # Migration: Ensure language column exists
    try:
        c.execute('ALTER TABLE users ADD COLUMN language TEXT DEFAULT "ar"')
    except:
        pass
    # Insert default welcome message if not exists
    c.execute('INSERT OR IGNORE INTO welcome_message (id, text) VALUES (1, ?)',
              ("🚀 <b>أهلاً بك في Rizer Elite Commander</b>\n\nأقوى نظام إبلاغ برمجياً لاصطياد الحسابات المخالفة.\nاستخدم القائمة أدناه للبدء.",))
    conn.commit()
    conn.close()

def get_welcome_message():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT text FROM welcome_message WHERE id = 1')
    res = c.fetchone()
    conn.close()
    return res[0] if res else "🚀 أهلاً بك!"

def set_welcome_message(text):
    conn = sqlite3.connect(DB_FILE)
    conn.execute('INSERT OR REPLACE INTO welcome_message (id, text) VALUES (1, ?)', (text,))
    conn.commit()
    conn.close()

def get_combos():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT id, name, combo_json FROM combos ORDER BY id')
    rows = c.fetchall()
    conn.close()
    return rows

def save_combo(name, combo_json):
    conn = sqlite3.connect(DB_FILE)
    conn.execute('INSERT INTO combos (name, combo_json) VALUES (?, ?)', (name, combo_json))
    conn.commit()
    conn.close()

def delete_combo(combo_id):
    conn = sqlite3.connect(DB_FILE)
    conn.execute('DELETE FROM combos WHERE id = ?', (combo_id,))
    conn.commit()
    conn.close()

def get_user_lang(user_id):
    try:
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('SELECT language FROM users WHERE user_id = ?', (user_id,))
        res = c.fetchone()
        conn.close()
        return res[0] if res else 'ar'
    except:
        return 'ar'

def set_user_lang(user_id, lang):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('UPDATE users SET language = ? WHERE user_id = ?', (lang, user_id))
    conn.commit()
    conn.close()

STRINGS = {
    'ar': {
        'start': "🚀 <b>أهلاً بك في Rizer Elite Commander</b>\n\nأقوى نظام إبلاغ برمجياً لاصطياد الحسابات المخالفة.\nاستخدم القائمة أدناه للبدء.\n\nاللغة الحالية: <b>العربية</b> 🇸🇦",
        'enter_target': "👤 <b>أرسل يوزر الحساب المستهدف:</b>\n(أو رابط الحساب)",
        'select_type': "🔽 <b>اختر نوع البلاغ:</b>\nاستخدم الأرقام أدناه",
        'enter_count': "🔢 <b>كم عدد الحسابات للهجوم؟</b>\n(أنت تملك <code>{count}</code> حسابات حالياً)",
        'attacking': "🚀 <b>بدأ الهجوم المكثف!</b>\n\n🎯 الهدف: <code>{target}</code>\n📂 النوع: <code>{type}</code>\n🔥 القوة: <code>{count}</code> حسابات",
        'success': "✅ <b>اكتمل الهجوم بنجاح!</b>\nتم إرسال كافة البلاغات بنجاح.",
        'not_sub': "🛑 <b>ليس لديك اشتراك نشط!</b>\n\nللحصول على كود التفعيل، تواصل مع المطور:\n👤 <a href='https://t.me/vppv4'>@vppv4</a>\n\nوأرسل الكود عبر الأمر:\n<code>/redeem RIZER-XXXXXXXX</code>",
        'invalid_type': "❌ نوع بلاغ غير صالح.",
        'no_sessions': "❌ لا تملك أي حسابات هجوم في خزنتك! أضف حسابات أولاً باستخدام /addsession",
        'resolving': "⏳ جاري فحص الحساب <code>{username}</code>...",
        'user_not_found': "❌ لم يتم العثور على الحساب أو الجلسة انتهت.",
        'mass_start': '🔄 <b>بدأ هجوم "Mass" المتكرر!</b>\nالهدف: <code>@{target}</code>\nاستخدم /stop للإيقاف.',
    },
    'en': {
        'start': "🚀 <b>Welcome to Rizer Elite Commander</b>\n\nThe most advanced reporting engine for Instagram.\nUse the menu below to get started.\n\nCurrent Language: <b>English</b> 🇺🇸",
        'enter_target': "👤 <b>Send the target username:</b>\n(Or profile link)",
        'select_type': "🔽 <b>Select report type:</b>\nUse the numbers below",
        'enter_count': "🔢 <b>How many accounts for attack?</b>\n(You have <code>{count}</code> active sessions)",
        'attacking': "🚀 <b>Attack Started!</b>\n\n🎯 Target: <code>{target}</code>\n📂 Type: <code>{type}</code>\n🔥 Power: <code>{count}</code> Sessions",
        'success': "✅ <b>Attack Completed Successfully!</b>\nAll reports have been delivered.",
        'not_sub': "🛑 <b>No active subscription!</b>\n\nTo get an activation code, contact the developer:\n👤 <a href='https://t.me/vppv4'>@vppv4</a>\n\nThen use the command:\n<code>/redeem RIZER-XXXXXXXX</code>",
        'invalid_type': "❌ Invalid report type.",
        'no_sessions': "❌ You have no attack accounts in your vault! Add some using /addsession",
        'resolving': "⏳ Resolving <code>{username}</code>...",
        'user_not_found': "❌ User not found or session expired.",
        'mass_start': "🔄 <b>Mass report started!</b>\nTarget: <code>@{target}</code>\nUse /stop to halt.",
    }
}

def get_string(user_id, key, **kwargs):
    lang = get_user_lang(user_id)
    text = STRINGS.get(lang, STRINGS['en']).get(key, key)
    return text.format(**kwargs)

def get_user_expiry(user_id):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT expiry_date FROM users WHERE user_id = ?', (user_id,))
    res = c.fetchone()
    conn.close()
    if res and res[0]:
        return datetime.fromisoformat(res[0])
    return None

def is_subscribed(user_id):
    if user_id == MASTER_ADMIN_ID:
        return True
    expiry = get_user_expiry(user_id)
    if expiry and expiry > datetime.now():
        return True
    return False

# ── Conversation states ──────────────────────────────────────────────────────
(ST_SESSION, ST_TARGET, ST_TYPE, ST_COUNT,
 ST_MASS_TARGET, ST_MASS_TYPE, ST_MASS_COUNT, ST_ATTACK_TARGET,
 ST_BROADCAST, ST_REVOKE_USER,
 ST_COMBO_NAME, ST_COMBO_ADDING, ST_COMBO_COUNT, ST_COMBO_ATTACK_TARGET,
 ST_EDIT_WELCOME) = range(15)

# ── Keyboards & UI Helpers ────────────────────────────────────────────────────
def type_keyboard(page=0, cols=4, per_page=16):
    types = list(FRX.REPORT_TYPES.items())
    start = page * per_page
    chunk = types[start:start + per_page]
    rows, row = [], []
    for i, (num, info) in enumerate(chunk):
        row.append(InlineKeyboardButton(f"{num}", callback_data=f"type_{num}"))
        if len(row) == cols:
            rows.append(row); row = []
    if row: rows.append(row)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀ Prev", callback_data=f"page_{page-1}"))
    if start + per_page < len(types):
        nav.append(InlineKeyboardButton("Next ▶", callback_data=f"page_{page+1}"))
    if nav: rows.append(nav)
    return InlineKeyboardMarkup(rows)

def combo_type_keyboard(page=0, show_save=False, lang='ar', cols=2, per_page=12):
    types = list(FRX.REPORT_TYPES.items())
    start = page * per_page
    chunk = types[start:start + per_page]
    rows, row = [], []
    for i, (num, info) in enumerate(chunk):
        name = info.get(lang, f"#{num}")
        row.append(InlineKeyboardButton(f"{name}", callback_data=f"ctype_{num}"))
        if len(row) == cols:
            rows.append(row); row = []
    if row: rows.append(row)
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("◀ السابق", callback_data=f"cpage_{page-1}"))
    if start + per_page < len(types):
        nav.append(InlineKeyboardButton("التالي ▶", callback_data=f"cpage_{page+1}"))
    if nav: rows.append(nav)
    if show_save:
        rows.append([InlineKeyboardButton("✅ حفظ التركيبة", callback_data="combo_save")])
    return InlineKeyboardMarkup(rows)

def types_legend(user_id, page=0, per_page=16):
    lang = get_user_lang(user_id)
    types = list(FRX.REPORT_TYPES.items())
    start = page * per_page
    chunk = types[start:start + per_page]
    return '\n'.join([f"<code>{num:2d}</code> — {info.get(lang, info.get('en'))}" for num, info in chunk])

def gen_random_key(length=12):
    chars = string.ascii_uppercase + string.digits
    return "RIZER-" + ''.join(random.choice(chars) for _ in range(length))

async def safe_delete_message(ctx, chat_id, message_id):
    try:
        await ctx.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except:
        pass

# ── Subscription & Admin Commands ─────────────────────────────────────────────
async def cmd_genkey(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid != MASTER_ADMIN_ID:
        await update.message.reply_text("⛔️ Not Authorized.")
        return
    
    args = ctx.args
    days = int(args[0]) if args and args[0].isdigit() else 7
    new_key = gen_random_key()
    
    conn = sqlite3.connect(DB_FILE)
    conn.execute('INSERT INTO keys (key_text, duration_days) VALUES (?, ?)', (new_key, days))
    conn.commit()
    conn.close()
    
    await update.message.reply_text(
        f"🔑 *New License Key Generated!*\n\n"
        f"<code>{new_key}</code>\n\n"
        f"Duration: {days} Days\n"
        f"Tell user to use: <code>/redeem {new_key}</code>",
        parse_mode='HTML'
    )

async def cmd_redeem(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    username = update.effective_user.username or "Unknown"
    if not ctx.args:
        await update.message.reply_text("⚠️ Use: <code>/redeem YOUR_KEY</code>", parse_mode='HTML')
        return
    
    key_input = ctx.args[0].strip()
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT duration_days, is_used FROM keys WHERE key_text = ?', (key_input,))
    res = c.fetchone()
    
    if not res:
        await update.message.reply_text("❌ Invalid Key.")
        conn.close()
        return
    if res[1] == 1:
        await update.message.reply_text("❌ This Key has already been used.")
        conn.close()
        return
    
    days = res[0]
    
    # Check current expiry
    c.execute('SELECT expiry_date FROM users WHERE user_id = ?', (uid,))
    user_res = c.fetchone()
    now = datetime.now()
    if user_res and user_res[0]:
        current_exp = datetime.fromisoformat(user_res[0])
        new_exp = max(now, current_exp) + timedelta(days=days)
    else:
        new_exp = now + timedelta(days=days)
        
    c.execute('''
        INSERT INTO users (user_id, username, expiry_date) VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET expiry_date = excluded.expiry_date, username = excluded.username
    ''', (uid, username, new_exp.isoformat()))
    
    c.execute('UPDATE keys SET is_used = 1, used_by = ?, used_date = ? WHERE key_text = ?',
              (uid, now.isoformat(), key_input))
    conn.commit()
    conn.close()
    
    await update.message.reply_text(f"✅ *Subscription Active!*\nYour plan ends on: {new_exp.strftime('%Y-%m-%d %H:%M')}", parse_mode='HTML')

async def cmd_ar(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    set_user_lang(uid, 'ar')
    await update.message.reply_text("✅ <b>تم ضبط اللغة إلى العربية.</b>", parse_mode='HTML')

async def cmd_en(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    set_user_lang(uid, 'en')
    await update.message.reply_text("✅ <b>Language set to English.</b>", parse_mode='HTML')

async def cmd_users(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid != MASTER_ADMIN_ID:
        return
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT user_id, username, expiry_date FROM users WHERE expiry_date > ?", (datetime.now().isoformat(),))
    rows = c.fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text("No active subscribers.")
        return
    msg = "👥 *Active Subscriptions:*\n\n"
    for r in rows:
        exp = datetime.fromisoformat(r[2]).strftime('%Y-%m-%d')
        msg += f"- `@{r[1]}` (`{r[0]}`) | Ends: {exp}\n"
    await update.message.reply_text(msg, parse_mode='HTML')

async def cmd_addsession(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_subscribed(uid):
        await update.message.reply_text("🛑 <b>Access Denied</b>", parse_mode='HTML')
        return

    raw_cookie = " ".join(ctx.args).strip()
    
    # Try to extract sessionid=... using regex
    sid_match = re.search(r'sessionid=([^; ]+)', raw_cookie)
    if sid_match:
        sess_cookie = sid_match.group(1)
    else:
        # If no sessionid= found, assume the raw text is the ID itself
        sess_cookie = raw_cookie

    # Basic validation: ensure it's not empty and has the right format (usually contains %3A)
    if not sess_cookie or len(sess_cookie) < 10:
        await update.message.reply_text("❌ <b>قيمة السيشن غير صالحة.</b>\nتأكد من نسخ الكوكيز بشكل كامل أو قيمة <code>sessionid</code> فقط.", parse_mode='HTML')
        return

    # Normalize to 'sessionid=VALUE'
    normalized_cookie = f"sessionid={sess_cookie}"
    
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    # السيشنات تُحفظ دائماً باسم الأدمن بغض النظر عمن أضافها
    c.execute('INSERT INTO user_sessions (user_id, session_cookie) VALUES (?, ?)', (MASTER_ADMIN_ID, normalized_cookie))
    conn.commit()
    
    c.execute('SELECT COUNT(*) FROM user_sessions WHERE user_id = ? AND is_active = 1', (MASTER_ADMIN_ID,))
    count = c.fetchone()[0]
    conn.close()
    
    await update.message.reply_text(f"✅ <b>Session Added to your Vault!</b>\n\nYou now have <code>{count}</code> active fake accounts ready for attack.", parse_mode='HTML')

async def cmd_mysessions(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_subscribed(uid):
        return
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT COUNT(*) FROM user_sessions WHERE user_id = ? AND is_active = 1', (MASTER_ADMIN_ID,))
    count = c.fetchone()[0]
    conn.close()
    msg = get_string(uid, 'no_sessions') if count == 0 else get_string(uid, 'enter_count', count=count)
    await update.message.reply_text(msg, parse_mode='HTML')

async def cmd_cleansessions(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if uid != MASTER_ADMIN_ID: return
    
    msg = await update.message.reply_text("⏳ <b>جاري فحص الحسابات وحذف المعطل منها...</b>\nقد يستغرق هذا بعض الوقت.", parse_mode='HTML')
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT id, session_cookie FROM user_sessions WHERE user_id = ? AND is_active = 1', (uid,))
    all_sessions = c.fetchall()
    
    loop = asyncio.get_event_loop()
    valid = 0
    invalid = 0
    for sid_id, sess_cookie in all_sessions:
        tid = await loop.run_in_executor(None, FRX.resolve_user_id, sess_cookie, 'instagram')
        if not tid:
            c.execute('DELETE FROM user_sessions WHERE id = ?', (sid_id,))
            invalid += 1
        else:
            valid += 1
    conn.commit()
    conn.close()
    
    await msg.edit_text(f"✅ <b>تم التنظيف!</b>\n\nشغال: {valid}\nمعطل (تم حذفه): {invalid}", parse_mode='HTML')

# ── General Commands (Require Subscription) ──────────────────────────────────

async def build_main_menu(uid, is_admin=False):
    keyboard = [
        [InlineKeyboardButton("🚀 بدء هجوم (Mass)", callback_data="start_mass")],
        [InlineKeyboardButton("⚙️ إعدادات النظام", callback_data="menu_settings")],
        [InlineKeyboardButton("💼 حساباتي (الترسانة)", callback_data="menu_sessions")],
        [InlineKeyboardButton("➕ إضافة حساب", callback_data="menu_addsession")],
        [InlineKeyboardButton("🧹 مسح الحسابات المعطلة", callback_data="menu_cleansessions")],
        [InlineKeyboardButton("🎯 تركيبات الهجوم", callback_data="menu_combos")],
    ]
    if is_admin:
        keyboard.append([InlineKeyboardButton("👑 لوحة الأدمن", callback_data="menu_admin")])
    return InlineKeyboardMarkup(keyboard)

async def safe_edit_or_send(q, text, reply_markup=None, parse_mode='HTML'):
    """يعدّل الرسالة إن كانت نصية، أو يرسل جديدة إن كانت صورة."""
    try:
        await q.edit_message_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
    except Exception as e:
        if 'no text' in str(e).lower() or 'photo' in str(e).lower() or 'caption' in str(e).lower():
            try:
                await q.message.delete()
            except: pass
            await q.message.reply_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
        else:
            try:
                await q.message.reply_text(text, parse_mode=parse_mode, reply_markup=reply_markup)
            except: pass

async def menu_callback_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    data = q.data
    sys_settings = get_user_settings(ctx)
    
    if data == "menu_main":
        is_admin = (uid == MASTER_ADMIN_ID)
        await safe_edit_or_send(q, get_welcome_message(), reply_markup=await build_main_menu(uid, is_admin))
        return


    elif data == "menu_sessions":
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('SELECT COUNT(*) FROM user_sessions WHERE user_id = ? AND is_active = 1', (MASTER_ADMIN_ID,))
        count = c.fetchone()[0]
        conn.close()
        msg = f"💼 <b>الحسابات المتاحة للهجوم:</b> <code>{count}</code> حساب."
        btns = [[InlineKeyboardButton("➕ إضافة حساب", callback_data="menu_addsession")],
                [InlineKeyboardButton("◀ رجوع", callback_data="menu_main")]]
        await safe_edit_or_send(q, msg, parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))
        
    elif data == "menu_addsession":
        msg = "💡 <b>لإضافة حساب وهمي جديد:</b>\\n\\nارسل الأمر كالتالي:\\n<code>/addsession sessionid=...</code>\\n\\nتأكد أن الحساب شغال وغير مبند ليتم قبوله."
        btns = [[InlineKeyboardButton("◀ رجوع", callback_data="menu_main")]]
        await safe_edit_or_send(q, msg, parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))
        
    elif data == "menu_settings":
        btns = [
            [InlineKeyboardButton("⏱️ وقت الإبلاغ", callback_data="set_timing")],
            [InlineKeyboardButton("❄️ التهدئة (Cooldown)", callback_data="set_cooldown")],
            [InlineKeyboardButton("⚡ سرعة الهجوم", callback_data="set_speed")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_main")]
        ]
        await safe_edit_or_send(q, "⚙️ <b>إعدادات النظام</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))
        
    elif data == "set_timing":
        btns = [
            [InlineKeyboardButton("فوري (0s)" + (" ✅" if sys_settings['reporting_time']=="instant" else ""), callback_data="v_timing_instant")],
            [InlineKeyboardButton("5 ثواني" + (" ✅" if sys_settings['reporting_time']=="5_seconds" else ""), callback_data="v_timing_5_seconds")],
            [InlineKeyboardButton("عشوائي (2-10s)" + (" ✅" if sys_settings['reporting_time']=="randomized" else ""), callback_data="v_timing_randomized")],
            [InlineKeyboardButton("ذكي (Smart)" + (" ✅" if sys_settings['reporting_time']=="smart" else ""), callback_data="v_timing_smart")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_settings")]
        ]
        await safe_edit_or_send(q, "⏱️ <b>إعدادات وقت الإبلاغ</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))
        
    elif data.startswith("v_timing_"):
        val = data.replace("v_timing_", "")
        sys_settings['reporting_time'] = val
        q.data = "set_timing"
        await menu_callback_handler(update, ctx)

    elif data == "set_cooldown":
        btns = [
            [InlineKeyboardButton("إيقاف" + (" ✅" if sys_settings['cooldown_mode']=="off" else ""), callback_data="v_cool_off")],
            [InlineKeyboardButton("متوسط (8-15s)" + (" ✅" if sys_settings['cooldown_mode']=="medium" else ""), callback_data="v_cool_medium")],
            [InlineKeyboardButton("ذكي (Smart)" + (" ✅" if sys_settings['cooldown_mode']=="smart" else ""), callback_data="v_cool_smart")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_settings")]
        ]
        await safe_edit_or_send(q, "❄️ <b>إعدادات التهدئة (Cooldown)</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data.startswith("v_cool_"):
        sys_settings['cooldown_mode'] = data.replace("v_cool_", "")
        btns = [
            [InlineKeyboardButton("إيقاف" + (" ✅" if sys_settings['cooldown_mode']=="off" else ""), callback_data="v_cool_off")],
            [InlineKeyboardButton("متوسط (8-15s)" + (" ✅" if sys_settings['cooldown_mode']=="medium" else ""), callback_data="v_cool_medium")],
            [InlineKeyboardButton("ذكي (Smart)" + (" ✅" if sys_settings['cooldown_mode']=="smart" else ""), callback_data="v_cool_smart")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_settings")]
        ]
        try: await safe_edit_or_send(q, "❄️ <b>إعدادات التهدئة (Cooldown)</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))
        except: pass

    elif data == "set_speed":
        btns = [
            [InlineKeyboardButton("بطيء (Slow)" + (" ✅" if sys_settings['speed_mode']=="slow" else ""), callback_data="v_spd_slow")],
            [InlineKeyboardButton("متوازن (Balanced)" + (" ✅" if sys_settings['speed_mode']=="balanced" else ""), callback_data="v_spd_balanced")],
            [InlineKeyboardButton("سريع (Fast)" + (" ✅" if sys_settings['speed_mode']=="fast" else ""), callback_data="v_spd_fast")],
            [InlineKeyboardButton("أقصى سرعة (Extreme)" + (" ✅" if sys_settings['speed_mode']=="extreme" else ""), callback_data="v_spd_extreme")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_settings")]
        ]
        await safe_edit_or_send(q, "⚡ <b>إعدادات السرعة</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data.startswith("v_spd_"):
        sys_settings['speed_mode'] = data.replace("v_spd_", "")
        btns = [
            [InlineKeyboardButton("بطيء (Slow)" + (" ✅" if sys_settings['speed_mode']=="slow" else ""), callback_data="v_spd_slow")],
            [InlineKeyboardButton("متوازن (Balanced)" + (" ✅" if sys_settings['speed_mode']=="balanced" else ""), callback_data="v_spd_balanced")],
            [InlineKeyboardButton("سريع (Fast)" + (" ✅" if sys_settings['speed_mode']=="fast" else ""), callback_data="v_spd_fast")],
            [InlineKeyboardButton("أقصى سرعة (Extreme)" + (" ✅" if sys_settings['speed_mode']=="extreme" else ""), callback_data="v_spd_extreme")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_settings")]
        ]
        try: await safe_edit_or_send(q, "⚡ <b>إعدادات السرعة</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))
        except: pass

    elif data == "menu_cleansessions":
        if uid != MASTER_ADMIN_ID: return
        await safe_edit_or_send(q, "⏳ <b>جاري فحص الحسابات وحذف المعطل منها...</b>\nقد يستغرق هذا بعض الوقت.")
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('SELECT id, session_cookie FROM user_sessions WHERE user_id = ? AND is_active = 1', (uid,))
        all_sessions = c.fetchall()
        
        loop = asyncio.get_event_loop()
        valid, invalid = 0, 0
        for sid_id, sess_cookie in all_sessions:
            tid = await loop.run_in_executor(None, FRX.resolve_user_id, sess_cookie, 'instagram')
            if not tid:
                c.execute('DELETE FROM user_sessions WHERE id = ?', (sid_id,))
                invalid += 1
            else: valid += 1
        conn.commit(); conn.close()
        
        btns = [[InlineKeyboardButton("◀ رجوع", callback_data="menu_main")]]
        await safe_edit_or_send(q, f"✅ <b>تم التنظيف!</b>\n\nشغال: {valid}\nمعطل (تم حذفه): {invalid}", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data == "set_smart":
        sf = sys_settings['smart_features']
        btns = [
            [InlineKeyboardButton("السرعة التلقائية" + (" ✅" if sf['auto_speed'] else " ❌"), callback_data="v_smt_auto_speed")],
            [InlineKeyboardButton("التهدئة التلقائية" + (" ✅" if sf['auto_cooldown'] else " ❌"), callback_data="v_smt_auto_cooldown")],
            [InlineKeyboardButton("التوقيت التكيفي" + (" ✅" if sf['adaptive_timing'] else " ❌"), callback_data="v_smt_adaptive_timing")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_settings")]
        ]
        await safe_edit_or_send(q, "🧠 <b>ميزات الذكاء الاصطناعي (Smart Mode)</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data.startswith("v_smt_"):
        feat = data.replace("v_smt_", "")
        sys_settings['smart_features'][feat] = not sys_settings['smart_features'][feat]
        sf = sys_settings['smart_features']
        btns = [
            [InlineKeyboardButton("السرعة التلقائية" + (" ✅" if sf['auto_speed'] else " ❌"), callback_data="v_smt_auto_speed")],
            [InlineKeyboardButton("التهدئة التلقائية" + (" ✅" if sf['auto_cooldown'] else " ❌"), callback_data="v_smt_auto_cooldown")],
            [InlineKeyboardButton("التوقيت التكيفي" + (" ✅" if sf['adaptive_timing'] else " ❌"), callback_data="v_smt_adaptive_timing")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_settings")]
        ]
        try: await safe_edit_or_send(q, "🧠 <b>ميزات الذكاء الاصطناعي (Smart Mode)</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))
        except: pass
        
    elif data == "menu_admin":
        btns = [
            [InlineKeyboardButton("🔑 إنشاء مفتاح تفعيل", callback_data="admin_genkey")],
            [InlineKeyboardButton("👥 المشتركون النشطون", callback_data="admin_users")],
            [InlineKeyboardButton("❌ إلغاء اشتراك مستخدم", callback_data="admin_revoke")],
            [InlineKeyboardButton("📢 رسالة جماعية", callback_data="admin_broadcast")],
            [InlineKeyboardButton("🖼️ تغيير صورة البداية", callback_data="admin_setmedia_info")],
            [InlineKeyboardButton("✏️ تعديل رسالة الترحيب", callback_data="admin_edit_welcome")],
            [InlineKeyboardButton("◀ رجوع", callback_data="menu_main")]
        ]
        await safe_edit_or_send(q, "👑 <b>لوحة الأدمن</b>", parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data == "admin_genkey":
        new_key = gen_random_key()
        conn = sqlite3.connect(DB_FILE)
        conn.execute('INSERT INTO keys (key_text, duration_days) VALUES (?, ?)', (new_key, 30))
        conn.commit(); conn.close()
        btns = [[InlineKeyboardButton("◀ رجوع", callback_data="menu_admin")]]
        await safe_edit_or_send(q, 
            f"🔑 <b>مفتاح جديد (30 يوم):</b>\n\n<code>/redeem {new_key}</code>\n\nأرسله للمستخدم.",
            parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data == "admin_users":
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute("SELECT user_id, username, expiry_date FROM users WHERE expiry_date > ?", (datetime.now().isoformat(),))
        rows = c.fetchall(); conn.close()
        if not rows:
            msg = "👥 <b>لا يوجد مشتركون نشطون.</b>"
        else:
            msg = "👥 <b>المشتركون النشطون:</b>\n\n"
            for r in rows:
                exp = datetime.fromisoformat(r[2]).strftime('%Y-%m-%d')
                uname = f"@{r[1]}" if r[1] else str(r[0])
                msg += f"• {uname} (<code>{r[0]}</code>) | ينتهي: {exp}\n"
        btns = [[InlineKeyboardButton("◀ رجوع", callback_data="menu_admin")]]
        await safe_edit_or_send(q, msg, parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data == "admin_setmedia_info":
        btns = [[InlineKeyboardButton("◀ رجوع", callback_data="menu_admin")]]
        await safe_edit_or_send(q, 
            "🖼️ <b>تغيير صورة/GIF البداية:</b>\n\nأرسل الصورة أو الصورة المتحركة ثم قم بالرد عليها بأمر:\n<code>/setmedia</code>",
            parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data == "admin_broadcast":
        if uid != MASTER_ADMIN_ID: return
        await safe_edit_or_send(q, "📢 <b>أرسل الرسالة التي تريد إرسالها لجميع المشتركين:</b>\n\nأو /cancel للإلغاء", parse_mode='HTML')
        return ST_BROADCAST

    elif data == "admin_revoke":
        if uid != MASTER_ADMIN_ID: return
        await safe_edit_or_send(q, "❌ <b>أرسل ID المستخدم الذي تريد إلغاء اشتراكه:</b>\n\nأو /cancel للإلغاء", parse_mode='HTML')
        return ST_REVOKE_USER
    elif data == "admin_edit_welcome":
        if uid != MASTER_ADMIN_ID: return
        current = get_welcome_message()
        await safe_edit_or_send(q, 
            f"✏️ <b>أرسل رسالة الترحيب الجديدة:</b>\n\n<b>الحالية:</b>\n{current}\n\nأو /cancel للإلغاء",
            parse_mode='HTML')
        return ST_EDIT_WELCOME

    elif data == "menu_combos":
        combos = get_combos()
        btns = []
        for c_id, c_name, _ in combos:
            btns.append([
                InlineKeyboardButton(f"🎯 {c_name}", callback_data=f"use_combo_{c_id}"),
                InlineKeyboardButton("🗑️", callback_data=f"del_combo_{c_id}")
            ])
        btns.append([InlineKeyboardButton("➕ تركيبة جديدة", callback_data="new_combo")])
        btns.append([InlineKeyboardButton("◀ رجوع", callback_data="menu_main")])
        text = "🎯 <b>تركيبات الهجوم</b>\nاضغط على تركيبة لتشغيلها أو 🗑️ لحذفها." if combos else "🎯 <b>لا توجد تركيبات بعد.</b>\nاضغط ➕ لإنشاء تركيبة جديدة."
        await safe_edit_or_send(q, text, parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))

    elif data.startswith("del_combo_"):
        combo_id = int(data.split("_")[-1])
        delete_combo(combo_id)
        combos = get_combos()
        btns = []
        for c_id, c_name, _ in combos:
            btns.append([
                InlineKeyboardButton(f"🎯 {c_name}", callback_data=f"use_combo_{c_id}"),
                InlineKeyboardButton("🗑️", callback_data=f"del_combo_{c_id}")
            ])
        btns.append([InlineKeyboardButton("➕ تركيبة جديدة", callback_data="new_combo")])
        btns.append([InlineKeyboardButton("◀ رجوع", callback_data="menu_main")])
        text = "🎯 <b>تركيبات الهجوم</b>" if combos else "🎯 <b>لا توجد تركيبات.</b>"
        try: await safe_edit_or_send(q, text, parse_mode='HTML', reply_markup=InlineKeyboardMarkup(btns))
        except: pass

    elif data == "new_combo":
        await safe_edit_or_send(q, 
            "➕ <b>إنشاء تركيبة جديدة</b>\n\nأرسل <b>اسم التركيبة</b>:\nمثال: <code>هجوم مكثف</code>\n\nأو /cancel للإلغاء",
            parse_mode='HTML')
        return ST_COMBO_NAME

    elif data.startswith("use_combo_"):
        combo_id = int(data.split("_")[-1])
        conn = sqlite3.connect(DB_FILE)
        c_row = conn.execute('SELECT name, combo_json FROM combos WHERE id = ?', (combo_id,)).fetchone()
        conn.close()
        if not c_row: return
        ctx.user_data['active_combo'] = {'id': combo_id, 'name': c_row[0], 'steps': json.loads(c_row[1])}
        steps_text = "\n".join([f"• نوع {s['type']}: {s['count']} بلاغ" for s in json.loads(c_row[1])])
        await safe_edit_or_send(q, 
            f"🎯 <b>تركيبة: {c_row[0]}</b>\n\n{steps_text}\n\n👤 أرسل يوزر الهدف:\nأو /cancel للإلغاء",
            parse_mode='HTML')
        return ST_COMBO_ATTACK_TARGET


async def cmd_setmedia(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != MASTER_ADMIN_ID: return
    msg = update.message
    if msg.reply_to_message: msg = msg.reply_to_message
    
    file_id = None
    ext = None
    if msg.photo:
        file_id = msg.photo[-1].file_id
        ext = ".jpg"
    elif msg.video:
        file_id = msg.video.file_id
        ext = ".mp4"
    elif msg.animation:
        file_id = msg.animation.file_id
        ext = ".mp4"
    elif msg.document and msg.document.file_name.lower().endswith(('.jpg', '.png', '.mp4', '.gif')):
        file_id = msg.document.file_id
        ext = ".mp4" if msg.document.file_name.lower().endswith(('.mp4', '.gif')) else ".jpg"
        
    if not file_id:
        await update.message.reply_text("❌ لم يتم العثور على وسائط. أرسل صورة أو فيديو مع أمر /setmedia أو قم بالرد عليها.")
        return
        
    f = await ctx.bot.get_file(file_id)
    for e in ['.jpg', '.mp4']:
        if os.path.exists('start_media'+e): os.remove('start_media'+e)
    
    await f.download_to_drive('start_media'+ext)
    await update.message.reply_text("✅ تم تحديث ميديا البداية بنجاح!")

async def cmd_update_code(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != MASTER_ADMIN_ID: return
    msg = update.message
    if msg.reply_to_message: msg = msg.reply_to_message
    
    if not msg.document or not msg.document.file_name.endswith('.py'):
        await update.message.reply_text("❌ يجب أن يكون ملف بايثون (.py). قم بالرد على ملف مع الأمر /update_code.")
        return
        
    f = await ctx.bot.get_file(msg.document.file_id)
    await f.download_to_drive(msg.document.file_name)
    await update.message.reply_text(f"✅ تم تحديث {msg.document.file_name} بنجاح! جاري إعادة التشغيل...")
    os.execv(sys.executable, ['python'] + sys.argv)

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_subscribed(uid):
        await update.message.reply_text(get_string(uid, 'not_sub'), parse_mode='HTML')
        return
    get_user_settings(ctx)
    is_admin = (uid == MASTER_ADMIN_ID)
    msg = get_welcome_message()
    media_path = None
    if os.path.exists('start_media.jpg'): media_path = 'start_media.jpg'
    elif os.path.exists('start_media.mp4'): media_path = 'start_media.mp4'
    
    if media_path:
        if media_path.endswith('.jpg'):
            await update.message.reply_photo(photo=open(media_path, 'rb'), caption=msg, parse_mode='HTML', reply_markup=await build_main_menu(uid, is_admin))
        else:
            await update.message.reply_animation(animation=open(media_path, 'rb'), caption=msg, parse_mode='HTML', reply_markup=await build_main_menu(uid, is_admin))
    else:
        await update.message.reply_text(msg, parse_mode='HTML', reply_markup=await build_main_menu(uid, is_admin))

async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    pass # Replaced by menu_settings logic

async def cmd_mass(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_subscribed(uid): return ConversationHandler.END
    await update.message.reply_text("👤 <b>أرسل يوزر الحساب المستهدف للشد المتعدد:</b>", parse_mode='HTML')
    return ST_MASS_TARGET

async def cmd_mass_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = update.effective_user.id
    if not is_subscribed(uid): return ConversationHandler.END
    p = await q.message.reply_text("👤 <b>أرسل يوزر الحساب المستهدف للشد المتعدد:</b>", parse_mode='HTML')
    ctx.user_data['cleanup_msgs'] = [p.message_id]
    return ST_MASS_TARGET

async def mass_got_target(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    for mid in ctx.user_data.get('cleanup_msgs', []) + [update.message.message_id]:
        await safe_delete_message(ctx, update.effective_chat.id, mid)
    ctx.user_data['cleanup_msgs'] = []
    username = clean_ig_username(update.message.text)
    
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    # جميع السيشنات مخزنة بـ MASTER_ADMIN_ID — الأدمن فقط يتحكم فيها
    c.execute('SELECT session_cookie FROM user_sessions WHERE user_id = ? AND is_active = 1', (MASTER_ADMIN_ID,))
    sessions = [r[0] for r in c.fetchall()]
    conn.close()
    
    if not sessions:
        await update.message.reply_text("❌ ليس لديك أي حسابات وهمية! أضفها عبر القائمة الرئيسية.")
        return ConversationHandler.END
        
    ctx.user_data['mass_sessions'] = sessions
    
    msg = await update.message.reply_text(get_string(uid, 'resolving', username=username), parse_mode='HTML')
    loop = asyncio.get_event_loop()
    tid = None
    for sess in sessions:
        tid = await loop.run_in_executor(None, FRX.resolve_user_id, sess, username)
        if tid:
            break
            
    if not tid:
        await msg.edit_text("❌ <b>لم يتم العثور على الحساب، أو أن جميع حساباتك الوهمية معطلة (Dead Sessions/Banned).</b>\\nيرجى التأكد من اليوزر أو إضافة حساب جديد.", parse_mode='HTML')
        return ConversationHandler.END
    ctx.user_data['target_id'] = tid
    ctx.user_data['target_username'] = username
    
    await msg.edit_text(f"✅ <code>@{username}</code>\\n\\n" + get_string(uid, 'select_type') + f"\\n\\n{types_legend(uid, 0)}", parse_mode='HTML', reply_markup=type_keyboard(0))
    return ST_MASS_TYPE

async def mass_type_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    uid = q.from_user.id
    lang = get_user_lang(uid)
    if q.data.startswith('page_'):
        page = int(q.data.split('_')[1])
        await safe_edit_or_send(q, get_string(uid, 'select_type') + f"\\n\\n{types_legend(uid, page)}", parse_mode='HTML', reply_markup=type_keyboard(page))
        return ST_MASS_TYPE
        
    rtype = int(q.data.split('_')[1])
    ctx.user_data['mass_type'] = rtype
    
    await safe_edit_or_send(q, f"🔢 <b>كم عدد البلاغات التي تريد إرسالها؟</b>\\n(أرسل رقماً، مثلاً 100)", parse_mode='HTML')
    return ST_MASS_COUNT

async def mass_got_count(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    for mid in ctx.user_data.get('cleanup_msgs', []) + [update.message.message_id]:
        await safe_delete_message(ctx, update.effective_chat.id, mid)
    ctx.user_data['cleanup_msgs'] = []
    count_text = update.message.text
    if not count_text.isdigit():
        p = await update.message.reply_text("❌ <b>الرجاء إدخال رقم صحيح.</b>", parse_mode='HTML')
        ctx.user_data['cleanup_msgs'] = [p.message_id]
        return ST_MASS_COUNT
        
    target_count = int(count_text)
    if target_count <= 0:
        p = await update.message.reply_text("❌ <b>الرجاء إدخال رقم أكبر من صفر.</b>", parse_mode='HTML')
        ctx.user_data['cleanup_msgs'] = [p.message_id]
        return ST_MASS_COUNT
        
    ctx.user_data['target_count'] = target_count
    
    uid = update.effective_user.id
    lang = get_user_lang(uid)
    rtype = ctx.user_data['mass_type']
    label = FRX.REPORT_TYPES.get(rtype, {}).get(lang, '??')
    target = ctx.user_data['target_username']
    tid = ctx.user_data['target_id']
    sessions = ctx.user_data['mass_sessions']
    sys_settings, smart_sys = get_user_settings(ctx)
    
    msg = await update.message.reply_text(f"🔄 <b>بدء الشد المتعدد!</b>\\nالهدف: <code>@{target}</code>\\nالنوع: {label}\\nعدد البلاغات المطلوب: {target_count}\\nعدد الحسابات: {len(sessions)}\\nاستخدم /stop للإيقاف.", parse_mode='HTML')

    async def mass_loop():
        stats = {'sent': 0, 'fail': 0}
        report_count = 0
        consecutive_failures = 0
        
        while report_count < target_count:
            total_delay, spd = calculate_total_delay(sys_settings, smart_sys)
            
            async def perform_report(sess_cookie):
                nonlocal consecutive_failures, report_count
                if report_count >= target_count:
                    return
                loop = asyncio.get_running_loop()
                t0 = time.time()
                try:
                    ok, d = await loop.run_in_executor(None, FRX.send_report, sess_cookie, tid, target, rtype)
                    resp_time = time.time() - t0
                    smart_sys.record_performance(ok, resp_time)
                    if ok: 
                        stats['sent'] += 1
                        consecutive_failures = 0
                        report_count += 1
                    else: 
                        stats['fail'] += 1
                        consecutive_failures += 1
                except Exception as e:
                    stats['fail'] += 1
                    consecutive_failures += 1
            
            batch_size = 3
            for i in range(0, len(sessions), batch_size):
                if report_count >= target_count:
                    break
                batch = sessions[i:i+batch_size]
                tasks = [perform_report(s) for s in batch]
                await asyncio.gather(*tasks)
                
                try:
                    await msg.edit_text(
                        f"🔄 <b>Mass Blasting...</b>\\n"
                        f"✅ <code>{stats['sent']}</code> / {target_count} | ❌ <code>{stats['fail']}</code>\\n"
                        f"Target: <code>@{target}</code>\\nType: {label}\\n"
                        f"Speed: {sys_settings['speed_mode']} | Cooldown: {sys_settings['cooldown_mode']}", 
                        parse_mode='HTML'
                    )
                except: pass
                
                if total_delay > 0 and sys_settings['speed_mode'] != 'extreme':
                    await asyncio.sleep(total_delay)
                elif sys_settings['speed_mode'] == 'extreme':
                    await asyncio.sleep(0.5)

            if consecutive_failures >= 10:
                try:
                    await msg.reply_text("🛑 <b>تم إيقاف الشد المتعدد!</b> فشل متكرر عالي (ربما حظر IP أو الحسابات محظورة).", parse_mode='HTML')
                except: pass
                break
                
        if report_count >= target_count:
            try:
                await msg.reply_text("✅ <b>تم الانتهاء من إرسال البلاغات المطلوبة!</b>", parse_mode='HTML')
            except: pass

    ctx.user_data['mass_task'] = asyncio.create_task(mass_loop())
    return ConversationHandler.END

async def cmd_stop(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    task = ctx.user_data.get('mass_task')
    if task and not task.done():
        task.cancel()
        await update.message.reply_text("⏹ STOPPED.")
    else:
        # Check for scheduled jobs
        jobs = SCHEDULER.get_jobs()
        if jobs:
            for job in jobs: job.remove()
            await update.message.reply_text("⏹ All scheduled waves cancelled!")
        else:
            await update.message.reply_text("Nothing running.")

async def execute_strike_wave_job(bot, chat_id, target_id, target_username, strategy_ids, sessions, wave_num):
    """Background job to fire a wave of reports from multiple sessions"""
    stats = {'sent': 0, 'fail': 0}
    tasks = []
    
    async def fire(sess_cookie, rtype):
        loop = asyncio.get_event_loop()
        ok, _ = await loop.run_in_executor(None, FRX.send_report, sess_cookie, target_id, target_username, rtype)
        if ok: stats['sent'] += 1
        else: stats['fail'] += 1

    for i, sess in enumerate(sessions):
        rtype = strategy_ids[i % len(strategy_ids)]
        tasks.append(fire(sess, rtype))
    
    await asyncio.gather(*tasks)
    
    msg = f"🌊 <b>Wave {wave_num} Complete!</b>\n🎯 Target: <code>@{target_username}</code>\n✅ Success: {stats['sent']}\n❌ Fail: {stats['fail']}"
    await bot.send_message(chat_id=chat_id, text=msg, parse_mode='HTML')

async def cmd_cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("❌ Cancelled.", reply_markup=None)
    return ConversationHandler.END

async def post_init(application):
    """Start scheduler after event loop is ready"""
    SCHEDULER.start()
    print('[SCHEDULER] Background Strike Engine Started.')

# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()






    app.add_handler(CommandHandler('start', cmd_start))
    app.add_handler(CommandHandler('setmedia', cmd_setmedia))
    app.add_handler(CommandHandler('update_code', cmd_update_code))
    app.add_handler(CommandHandler('status', cmd_status))
    app.add_handler(CommandHandler('stop', cmd_stop))
    app.add_handler(CommandHandler('genkey', cmd_genkey))
    app.add_handler(CommandHandler('redeem', cmd_redeem))
    app.add_handler(CommandHandler('users', cmd_users))
    app.add_handler(CommandHandler('addsession', cmd_addsession))
    app.add_handler(CommandHandler('mysessions', cmd_mysessions))
    app.add_handler(CommandHandler('cleansessions', cmd_cleansessions))
    app.add_handler(CommandHandler('ar', cmd_ar))
    app.add_handler(CommandHandler('en', cmd_en))
    
    
    
    app.add_handler(CallbackQueryHandler(menu_callback_handler, pattern=r'^(menu_|set_|v_cool_|v_spd_|v_timing_|v_smt_|admin_)'))



    mass_conv = ConversationHandler(
        entry_points=[
            CommandHandler('mass', cmd_mass),
            CallbackQueryHandler(cmd_mass_callback, pattern='^start_mass$')
        ],
        states={
            ST_MASS_TARGET: [MessageHandler(filters.TEXT & ~filters.COMMAND, mass_got_target)],
            ST_MASS_TYPE: [CallbackQueryHandler(mass_type_callback, pattern=r'^type_|page_')],
            ST_MASS_COUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, mass_got_count)],
        },
        fallbacks=[CommandHandler('cancel', cmd_cancel)], name='mass_conv'
    )
    app.add_handler(mass_conv)

    async def admin_got_broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != MASTER_ADMIN_ID:
            return ConversationHandler.END
        text = update.message.text
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('SELECT user_id FROM users')
        user_ids = [r[0] for r in c.fetchall()]
        conn.close()
        sent, fail = 0, 0
        for uid2 in user_ids:
            try:
                await ctx.bot.send_message(chat_id=uid2, text=text, parse_mode='HTML')
                sent += 1
            except:
                fail += 1
        await update.message.reply_text(f"📢 <b>تم الإرسال!</b>\n✅ نجح: {sent} | ❌ فشل: {fail}", parse_mode='HTML')
        return ConversationHandler.END

    async def admin_got_revoke(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != MASTER_ADMIN_ID:
            return ConversationHandler.END
        uid_text = update.message.text.strip()
        if not uid_text.lstrip('-').isdigit():
            await update.message.reply_text("❌ أرسل ID رقمي صحيح.")
            return ST_REVOKE_USER
        target_uid = int(uid_text)
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('UPDATE users SET expiry_date = ? WHERE user_id = ?', (datetime.now().isoformat(), target_uid))
        affected = c.rowcount
        conn.commit(); conn.close()
        if affected:
            await update.message.reply_text(f"✅ تم إلغاء اشتراك المستخدم <code>{target_uid}</code> بنجاح.", parse_mode='HTML')
        else:
            await update.message.reply_text(f"❌ لم يتم إيجاد المستخدم <code>{target_uid}</code>.", parse_mode='HTML')
        return ConversationHandler.END

    async def admin_got_edit_welcome(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id != MASTER_ADMIN_ID:
            return ConversationHandler.END
        new_text = update.message.text
        set_welcome_message(new_text)
        await update.message.reply_text("✅ <b>تم تحديث رسالة الترحيب بنجاح!</b>", parse_mode='HTML')
        return ConversationHandler.END

    async def combo_got_name(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        if not is_subscribed(update.effective_user.id):
            return ConversationHandler.END
        name = update.message.text.strip()
        ctx.user_data['combo_building'] = {'name': name, 'steps': []}
        lang = get_user_lang(update.effective_user.id)
        await update.message.reply_text(
            f"✅ الاسم: <b>{name}</b>\n\nاختر نوع البلاغ الذي تريد إضافته للتركيبة:",
            parse_mode='HTML', reply_markup=combo_type_keyboard(0, False, lang))
        return ST_COMBO_ADDING

    async def combo_type_selected(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        q = update.callback_query
        await q.answer()
        data = q.data
        lang = get_user_lang(update.effective_user.id)
        if data.startswith('cpage_'):
            page = int(data.split('_')[1])
            await safe_edit_or_send(q, "اختر نوع البلاغ الذي تريد إضافته للتركيبة:", reply_markup=combo_type_keyboard(page, bool(ctx.user_data['combo_building']['steps']), lang))
            return ST_COMBO_ADDING
        
        rtype = int(data.split('_')[1])
        ctx.user_data['combo_building']['current_type'] = rtype
        type_name = FRX.REPORT_TYPES.get(rtype, {}).get(lang, f"#{rtype}")
        await safe_edit_or_send(q, f"🔢 <b>كم عدد البلاغات من نوع:</b>\n{type_name}؟\n\nأرسل العدد كرقم (مثال: 5):", parse_mode='HTML')
        return ST_COMBO_COUNT

    async def combo_got_count(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        text = update.message.text.strip()
        if not text.isdigit():
            await update.message.reply_text("❌ أرسل رقماً صحيحاً فقط:", parse_mode='HTML')
            return ST_COMBO_COUNT
        count = int(text)
        rtype = ctx.user_data['combo_building']['current_type']
        steps = ctx.user_data['combo_building']['steps']
        steps.append({'type': rtype, 'count': count})
        lang = get_user_lang(update.effective_user.id)
        lines = "\n".join([f"• {FRX.REPORT_TYPES.get(s['type'], {}).get(lang, '#' + str(s['type']))}: {s['count']} بلاغ" for s in steps])
        await update.message.reply_text(
            f"✅ تمت الإضافه!\n\n<b>التركيبة حتى الآن:</b>\n{lines}\n\nأضف نوعاً آخر أو اضغط ✅ حفظ التركيبة:",
            parse_mode='HTML', reply_markup=combo_type_keyboard(0, True, lang))
        return ST_COMBO_ADDING

    async def combo_save_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        q = update.callback_query
        await q.answer()
        building = ctx.user_data.get('combo_building', {})
        if not building.get('steps'):
            await safe_edit_or_send(q, "❌ أضف نوع بلاغ واحد على الأقل قبل الحفظ.")
            return ST_COMBO_ADDING
        save_combo(building['name'], json.dumps(building['steps']))
        await safe_edit_or_send(q, f"✅ <b>تم حفظ التركيبة: {building['name']}</b>\n\nيمكنك استخدامها من قائمة 🎯 التركيبات.", parse_mode='HTML')
        return ConversationHandler.END

    async def combo_got_target(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid2 = update.effective_user.id
        username = clean_ig_username(update.message.text)
        combo = ctx.user_data.get('active_combo', {})
        steps = combo.get('steps', [])
        if not steps:
            await update.message.reply_text("❌ خطأ في التركيبة.")
            return ConversationHandler.END
        conn = sqlite3.connect(DB_FILE)
        c = conn.cursor()
        c.execute('SELECT session_cookie FROM user_sessions WHERE user_id = ? AND is_active = 1', (MASTER_ADMIN_ID,))
        sessions = [r[0] for r in c.fetchall()]
        conn.close()
        if not sessions:
            await update.message.reply_text("❌ لا توجد حسابات هجوم! أضف أولاً عبر /addsession")
            return ConversationHandler.END
        sys_settings = get_user_settings(ctx)
        msg = await update.message.reply_text(
            f"🎯 <b>هجوم تركيبة: {combo['name']}</b>\nالهدف: <code>@{username}</code>\nجاري الحل...", parse_mode='HTML')
        loop = asyncio.get_event_loop()
        tid = None
        for sess in sessions:
            tid = await loop.run_in_executor(None, FRX.resolve_user_id, sess, username)
            if tid: break
        if not tid:
            await msg.edit_text("❌ لم يتم العثور على الحساب.")
            return ConversationHandler.END
        total_reports = sum(s['count'] for s in steps)
        total_reports = sum(s['count'] for s in steps) * len(sessions)
        await msg.edit_text(f"🚀 <b>بدأ هجوم التركيبة!</b>\nالهدف: <code>@{username}</code>\n📊 إجمالي البلاغات: {total_reports} ({len(sessions)} سشن × {sum(s['count'] for s in steps)})", parse_mode='HTML')
        async def run_combo():
            stats = {'sent': 0, 'fail': 0}
            active_sessions = list(sessions)
            for sess in active_sessions:
                for step in steps:
                    rtype, count = step['type'], step['count']
                    for _ in range(count):
                        ok, reason = await loop.run_in_executor(None, FRX.send_report, sess, tid, username, rtype)
                        if ok: stats['sent'] += 1
                        else:
                            stats['fail'] += 1
                            error_msg = f"[Combo] Report failed for {username} type {rtype}: {reason}"
                            print(error_msg)
                            if any(err in reason for err in ["NetworkError", "NoTokens", "InitBlocked", "NoContext"]):
                                try:
                                    conn = sqlite3.connect(DB_FILE)
                                    c = conn.cursor()
                                    c.execute('DELETE FROM user_sessions WHERE session_cookie = ?', (sess,))
                                    conn.commit()
                                    conn.close()
                                    await msg.reply_text("🗑️ تم حذف حساب (سشن) متعطل تلقائياً لحماية الهجوم.")
                                except Exception as e: print(e)
                                break  # انتقل للسشن التالي
                        delay, _ = calculate_total_delay(sys_settings)
                        await asyncio.sleep(min(delay, 5))
            try:
                await msg.reply_text(f"✅ <b>اكتملت التركيبة!</b>\n✅ نجح: {stats['sent']} | ❌ فشل: {stats['fail']}", parse_mode='HTML')
            except: pass
        asyncio.create_task(run_combo())
        return ConversationHandler.END

    admin_conv = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(menu_callback_handler, pattern='^admin_broadcast$'),
            CallbackQueryHandler(menu_callback_handler, pattern='^admin_revoke$'),
            CallbackQueryHandler(menu_callback_handler, pattern='^admin_edit_welcome$'),
            CallbackQueryHandler(menu_callback_handler, pattern='^new_combo$'),
            CallbackQueryHandler(menu_callback_handler, pattern='^use_combo_'),
        ],
        states={
            ST_BROADCAST: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_got_broadcast)],
            ST_REVOKE_USER: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_got_revoke)],
            ST_EDIT_WELCOME: [MessageHandler(filters.TEXT & ~filters.COMMAND, admin_got_edit_welcome)],
            ST_COMBO_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, combo_got_name)],
            ST_COMBO_ADDING: [
                CallbackQueryHandler(combo_type_selected, pattern='^ctype_|cpage_'),
                CallbackQueryHandler(combo_save_handler, pattern='^combo_save$'),
            ],
            ST_COMBO_COUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, combo_got_count)],
            ST_COMBO_ATTACK_TARGET: [MessageHandler(filters.TEXT & ~filters.COMMAND, combo_got_target)],
        },
        fallbacks=[CommandHandler('cancel', cmd_cancel)], name='admin_conv'
    )

    app.add_handler(admin_conv)
    
    print('[BOT] Rizer Elite Online. Press Ctrl+C to stop.')

    app.run_polling(drop_pending_updates=True)

if __name__ == '__main__':
    main()
