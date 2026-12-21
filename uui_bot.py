import os
import sqlite3
import threading
import time
from flask import Flask
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = "9131059324:AAE9HjUVVlA7wS-cfcgbsB5w6VfU1sLQAjs"
CHANNEL_ID = -1005765888031
CHANNEL_LINK = "https://t.me/+MWx09hUgwSI2MDM1"  # <-- Apna channel link daalein
OWNER_ID = 8923985884  # <-- Apni Telegram User ID daalein
OWNER_USERNAME = "@SULTANxBHAI"  # <-- Apna owner username (@ ke bina ya saath) daalein

app = Flask(__name__)


@app.route("/")
def health_check():
    return "BOT ALL UPDATE 24/7 ONLINE", 200


def run_keep_alive():
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


def normalize_username(uname):
    if not uname:
        return "OWENFLEXI01"
    clean = uname.strip()
    if clean.startswith("https://t.me/"):
        clean = clean.replace("https://t.me/", "", 1)
    if clean.startswith("http://t.me/"):
        clean = clean.replace("http://t.me/", "", 1)
    return clean.lstrip("@").strip() or "OWENFLEXI01"


def normalize_channel_url(link):
    clean = (link or "").strip()
    if clean.startswith("@"):
        return f"https://t.me/{clean[1:]}"
    if not clean.startswith("http"):
        return f"https://t.me/{clean.lstrip('/')}"
    return clean


OWNER_USERNAME = normalize_username(OWNER_USERNAME)
CHANNEL_LINK = normalize_channel_url(CHANNEL_LINK)

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# ---------------- DATABASE SETUP ----------------
conn = sqlite3.connect("bot_users.db", check_same_thread=False)
cursor = conn.cursor()
cursor.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY)")
cursor.execute(
    """
    CREATE TABLE IF NOT EXISTS user_issues (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        username TEXT,
        message_text TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """
)
cursor.execute(
    """
    CREATE TABLE IF NOT EXISTS chat_history (
        user_id INTEGER PRIMARY KEY,
        last_topic TEXT,
        last_reply TEXT
    )
    """
)
cursor.execute(
    """
    CREATE TABLE IF NOT EXISTS broadcasts (
        broadcast_id INTEGER PRIMARY KEY AUTOINCREMENT,
        message_text TEXT,
        total_targets INTEGER,
        created_at INTEGER
    )
    """
)
cursor.execute(
    """
    CREATE TABLE IF NOT EXISTS broadcast_deliveries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        broadcast_id INTEGER,
        user_id INTEGER,
        status TEXT,
        seen INTEGER DEFAULT 0,
        seen_at INTEGER,
        UNIQUE(broadcast_id, user_id)
    )
    """
)
cursor.execute(
    """
    CREATE TABLE IF NOT EXISTS bot_sent_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        log_type TEXT,
        preview TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """
)
conn.commit()


def is_owner(user_id):
    return int(user_id) == int(OWNER_ID)


def is_own_channel_admin(user_id):
    if is_owner(user_id):
        return True
    try:
        member = bot.get_chat_member(CHANNEL_ID, user_id)
        return member.status in ("creator", "administrator")
    except Exception:
        return False


def add_user(user_id):
    cursor.execute("INSERT OR IGNORE INTO users (user_id) VALUES (?)", (user_id,))
    conn.commit()


def get_all_users():
    cursor.execute("SELECT user_id FROM users")
    return [row[0] for row in cursor.fetchall()]


def log_bot_send(user_id, log_type, preview):
    cursor.execute(
        "INSERT INTO bot_sent_logs (user_id, log_type, preview) VALUES (?, ?, ?)",
        (user_id, log_type, preview[:160]),
    )
    conn.commit()


def save_issue(user_id, username, text):
    cursor.execute(
        "INSERT INTO user_issues (user_id, username, message_text) VALUES (?, ?, ?)",
        (user_id, username or "no_username", text),
    )
    conn.commit()


def save_context(user_id, topic, reply):
    cursor.execute(
        """
        INSERT INTO chat_history (user_id, last_topic, last_reply)
        VALUES (?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            last_topic = excluded.last_topic,
            last_reply = excluded.last_reply
        """,
        (user_id, topic, reply),
    )
    conn.commit()


def get_contact_only_button():
    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton(
            "💬 𝐂𝐨𝐧𝐭𝐚𝐜𝐭 𝐎𝐰𝐧𝐞𝐫",
            url=f"https://t.me/{OWNER_USERNAME}",
        )
    )
    return markup


def get_extra_buttons(include_channel=True):
    markup = InlineKeyboardMarkup()
    if include_channel:
        markup.add(InlineKeyboardButton("📢 𝐉𝐨𝐢𝐧 𝐌𝐚𝐢𝐧 𝐂𝐡𝐚𝐧𝐧𝐞𝐥", url=CHANNEL_LINK))
    markup.add(
        InlineKeyboardButton(
            "💬 𝐂𝐨𝐧𝐭𝐚𝐜𝐭 𝐎𝐰𝐧𝐞𝐫",
            url=f"https://t.me/{OWNER_USERNAME}",
        )
    )
    return markup


def get_broadcast_buttons(broadcast_id):
    markup = get_extra_buttons(include_channel=True)
    markup.add(
        InlineKeyboardButton(
            "👁 𝐌𝐚𝐫𝐤 𝐀𝐬 𝐒𝐞𝐞𝐧 / 𝐂𝐨𝐧𝐟𝐢𝐫𝐦",
            callback_data=f"seen_bc:{broadcast_id}",
        )
    )
    return markup


def get_owner_broadcast_tracker_button(broadcast_id):
    markup = InlineKeyboardMarkup()
    markup.add(
        InlineKeyboardButton(
            "📊 𝐂𝐡𝐞𝐜𝐤 𝐒𝐞𝐞𝐧 𝐒𝐭𝐚𝐭𝐮𝐬",
            callback_data=f"stats_bc:{broadcast_id}",
        )
    )
    return markup


def format_duration(seconds):
    if seconds < 60:
        return f"{seconds}s"
    mins = seconds // 60
    if mins < 60:
        return f"{mins} min"
    hours = mins // 60
    rem_mins = mins % 60
    return f"{hours}h {rem_mins}m"


# ---------------- SMART CONVERSATION ENGINE ----------------
SMART_KNOWLEDGE_BASE = {
    "channel_about": {
        "keywords": [
            "tumhara channel", "channel kaisa", "channel kesa", "channel kya",
            "about channel", "channel updates", "kya milta hai", "kis bare mein",
        ],
        "replies": [
            "Haan bilkul, apna channel <b>𝐁𝐎𝐓 𝐀𝐋𝐋 𝐔𝐏𝐃𝐀𝐓𝐄</b> mast chal raha hai — saare latest updates aur alerts yahin aate hain.",
            "Channel ekdam active hai, time-to-time kaam ke updates aur announcements milte rehte hain.",
        ],
    },
    "greetings": {
        "keywords": [
            "hi", "hii", "hiii", "hello", "hey", "yo", "sup", "namaste",
            "sat sri akal", "adaab", "kem cho", "gm", "good morning",
            "good afternoon", "good evening", "good night", "gn", "hola",
        ],
        "replies": [
            "Hey! Kya haal hai? Sab badhiya chal raha hai na?",
            "Hello! Batao aaj kya scene hai?",
            "Yo! Kaise ho, koi update chahiye ya normal baat karni hai?",
        ],
    },
    "how_are_you": {
        "keywords": [
            "kya haal", "kya haal hai", "kaise ho", "kaisi ho", "how are you",
            "how r u", "whats up", "what's up", "wassup", "kaisa hai", "theek ho",
            "thik ho", "sab badhiya", "kya chal raha", "kya chal rha",
        ],
        "replies": [
            "Haan, bilkul acha hoon! Tum batao, apna kya haal hai?",
            "Mast hoon, 24/7 active. Tum sunao, sab ok?",
            "Ekdam badhiya! Tumhara din kaisa chal raha hai?",
        ],
    },
    "problems_stress": {
        "keywords": [
            "pareshan", "tension", "problem", "issue", "dikkat", "sad", "dukhi",
            "stress", "depressed", "help", "madad", "stuck", "ghabra", "dar",
            "hurt", "bura laga", "thak gaya", "thak gayi", "bore", "boriyat",
            "akela", "lonely", "sleep", "neend", "cant sleep", "fail", "loss",
        ],
        "replies": [
            "Koi baat nahi, khul ke likh do kya hua hai — maine note kar liya hai aur owner tak pahunch jayega.",
            "Tension mat lo, thoda detail mein batao taaki sahi se samajh aaye.",
        ],
    },
    "bot_channel_approval": {
        "keywords": [
            "approve", "approval", "pending", "request", "join", "channel",
            "link", "update", "updates", "kab hoga", "kab milega", "access",
            "not approved", "reject", "entry", "admin",
        ],
        "replies": [
            "Join request active ho to thoda wait karo, approve hote hi yahin DM aa jayega.",
            "Updates ka flow live hai. Agar zyada time ho gaya ho to apni ID/detail likh do.",
        ],
    },
    "payments_orders": {
        "keywords": [
            "payment", "paisa", "paise", "upi", "qr", "refund", "price",
            "rate", "charge", "fees", "order", "delivery", "pending payment",
            "scam", "fraud", "receipt", "screenshot", "stars",
        ],
        "replies": [
            "Payment ya order ki detail yahan bhej do, record mein save kar leta hoon.",
            "Transaction stuck ho to exact time aur issue likh do — random DMs se bachke rehna.",
        ],
    },
    "technical_bugs": {
        "keywords": [
            "error", "bug", "crash", "not working", "kaam nahi", "band",
            "slow", "lag", "server", "down", "login", "otp", "account",
            "banned", "block", "token", "api", "fix",
        ],
        "replies": [
            "Kaunsa step ya error aa raha hai, thoda clear batao.",
            "Ek baar retry karke dekho; phir bhi na chale to error text yahin paste kar do.",
        ],
    },
    "thanks_appreciation": {
        "keywords": [
            "thanks", "thank you", "thx", "shukriya", "dhanyawad", "nice",
            "awesome", "great", "op", "mast", "zabardast", "love", "best",
            "super", "legend", "respect",
        ],
        "replies": [
            "Welcome! Zaroorat pade to bol dena.",
            "Shukriya! Aise hi connected raho.",
        ],
    },
    "identity_owner": {
        "keywords": [
            "kaun ho", "who are you", "bot", "owner", "admin", "creator",
            "kisne banaya", "naam kya", "name", "contact", "support",
        ],
        "replies": [
            "Main <b>𝐁𝐎𝐓 𝐀𝐋𝐋 𝐔𝐏𝐃𝐀𝐓𝐄</b> ka assistant hoon — updates aur support ke liye.",
            "Direct owner se baat karni ho to niche <b>Contact Owner</b> button daba sakte ho.",
        ],
    },
    "farewell": {
        "keywords": [
            "bye", "byee", "alvida", "chalta hoon", "chalti hoon", "tc",
            "take care", "milte hain", "see you", "later", "nikalta hoon",
        ],
        "replies": [
            "Haan, take care! Jab bhi zaroorat ho aa jana.",
            "Bye, apna khayal rakhna.",
        ],
    },
}

DEFAULT_LONG_GUIDE_TEXT = (
    "<b>🤖 𝐁𝐎𝐓 𝐀𝐋𝐋 𝐔𝐏𝐃𝐀𝐓𝐄 — 𝐇𝐞𝐥𝐩 & 𝐂𝐡𝐚𝐭 𝐆𝐮𝐢𝐝𝐞</b>\n\n"
    "1. <b>Daily Chat:</b> Hi, kya haal, kaise ho, channel kaisa hai.\n"
    "2. <b>Support:</b> Koi problem, payment, refund ya technical issue ho to likh do.\n"
    "3. <b>Updates:</b> Join request aur channel updates yahin milenge."
)


def pick_reply(text, user_id):
    lower = text.lower().strip()

    if lower in {"kya haal", "kya haal?", "kya haal hai", "kya haal hai?"}:
        reply = "Haan, acha hoon! Tum batao, apna kya haal hai?"
        save_context(user_id, "how_are_you", reply)
        return reply
    if lower in {"kaise ho", "kaise ho?", "how are you", "how are you?"}:
        reply = "Bilkul badhiya hoon, tum batao?"
        save_context(user_id, "how_are_you", reply)
        return reply
    if lower in {"haan", "han", "yes", "ok", "okay", "hmm", "hm", "acha", "accha"}:
        reply = "Theek hai, aage batao kya scene hai?"
        save_context(user_id, "ack", reply)
        return reply
    if lower in {"nahi", "no", "nope", "na"}:
        reply = "Samajh gaya, kuch aur poochhna ho to bata dena."
        save_context(user_id, "neg", reply)
        return reply

    best_intent = None
    best_score = 0
    for intent, data in SMART_KNOWLEDGE_BASE.items():
        score = sum(1 for kw in data["keywords"] if kw in lower)
        if score > best_score:
            best_score = score
            best_intent = intent

    if best_intent and best_score > 0:
        replies = SMART_KNOWLEDGE_BASE[best_intent]["replies"]
        idx = abs(hash(lower + str(user_id))) % len(replies)
        reply = replies[idx]
        save_context(user_id, best_intent, reply)
        return reply

    reply = "Sahi hai, thoda aur clear bata doge to main exact help kar dunga."
    save_context(user_id, "fallback", reply)
    return reply


# ---------------- JOIN REQUEST & APPROVE ----------------
@bot.chat_join_request_handler()
def handle_join_request(req):
    if req.chat.id != CHANNEL_ID:
        return

    user = req.from_user
    add_user(user.id)
    name = user.first_name or "Friend"

    dm_text = (
        f"<b>✨ 𝐖𝐞𝐥𝐜𝐨𝐦𝐞 𝐭𝐨 𝐁𝐎𝐓 𝐀𝐋𝐋 𝐔𝐏𝐃𝐀𝐓𝐄! ✨</b>\n\n"
        f"𝐇𝐞𝐲 <b>{name}</b>,\n"
        f"𝐘𝐨𝐮𝐫 𝐣𝐨𝐢𝐧 𝐫𝐞𝐪𝐮𝐞𝐬𝐭 𝐡𝐚𝐬 𝐛𝐞𝐞𝐧 𝐫𝐞𝐜𝐞𝐢𝐯𝐞𝐝. 𝐏𝐥𝐞𝐚𝐬𝐞 𝐰𝐚𝐢𝐭 𝐚 𝐦𝐨𝐦𝐞𝐧𝐭 — "
        f"𝐢𝐭 𝐰𝐢𝐥𝐥 𝐛𝐞 𝐚𝐩𝐩𝐫𝐨𝐯𝐞𝐝 𝐬𝐡𝐨𝐫𝐭𝐥𝐲.\n\n"
        f"<i>𝐒𝐭𝐚𝐲 𝐭𝐮𝐧𝐞𝐝 𝐟𝐨𝐫 𝐚𝐥𝐥 𝐭𝐡𝐞 𝐥𝐚𝐭𝐞𝐬𝐭 𝐮𝐩𝐝𝐚𝐭𝐞𝐬!</i>"
    )

    try:
        bot.send_message(user.id, dm_text, reply_markup=get_extra_buttons(include_channel=True))
        log_bot_send(user.id, "join_request_dm", dm_text)
    except Exception as e:
        print(f"DM error ({user.id}): {e}")


@bot.message_handler(commands=["start"])
def start_cmd(message):
    user = message.from_user
    add_user(user.id)
    name = user.first_name or "Friend"

    if is_owner(user.id):
        bot.reply_to(
            message,
            f"<b>👑 𝐖𝐞𝐥𝐜𝐨𝐦𝐞 𝐎𝐰𝐧𝐞𝐫, {name}!</b>\n"
            f"Tum verify ho gaye ho (<code>{user.id}</code>).\n\n"
            f"• <code>/broadcast TEXT</code> — Sabko bhejo + seen tracker\n"
            f"• <code>/seen ID</code> — Broadcast ka live seen report\n"
            f"• <code>/sent_logs</code> — Bot ne kisko kya bheja\n"
            f"• <code>/issues</code> — Users ki problems\n"
            f"• <code>/approve USER_ID</code> — Channel request approve",
            reply_markup=get_extra_buttons(include_channel=True),
        )
        return

    bot.reply_to(
        message,
        f"<b>👋 𝐇𝐞𝐥𝐥𝐨 {name}!</b>\n"
        f"𝐘𝐨𝐮 𝐰𝐢𝐥𝐥 𝐫𝐞𝐜𝐞𝐢𝐯𝐞 𝐚𝐥𝐥 𝐢𝐦𝐩𝐨𝐫𝐭𝐚𝐧𝐭 𝐮𝐩𝐝𝐚𝐭𝐞𝐬 𝐡𝐞𝐫𝐞.\n"
        f"Apni baat ya koi bhi problem yahan likh sakte ho.",
        reply_markup=get_extra_buttons(include_channel=True),
    )


@bot.message_handler(commands=["help"])
def help_cmd(message):
    add_user(message.from_user.id)
    bot.reply_to(message, DEFAULT_LONG_GUIDE_TEXT, reply_markup=get_contact_only_button())


@bot.message_handler(commands=["approve"])
def approve_user(message):
    # Sirf apne channel ka owner/admin hi approve kar sake
    if message.chat.type != "private" and message.chat.id != CHANNEL_ID:
        return
    if not is_own_channel_admin(message.from_user.id):
        bot.reply_to(message, "❌ Sirf is channel ke admin/owner hi approve kar sakte hain.")
        return

    parts = message.text.split()
    if len(parts) != 2 or not parts[1].isdigit():
        bot.reply_to(message, "<b>Usage:</b> <code>/approve USER_ID</code>")
        return

    target_id = int(parts[1])
    add_user(target_id)
    try:
        bot.approve_chat_join_request(CHANNEL_ID, target_id)
        approve_text = (
            f"<b>✅ 𝐑𝐞𝐪𝐮𝐞𝐬𝐭 𝐀𝐩𝐩𝐫𝐨𝐯𝐞𝐝!</b>\n\n"
            f"𝐘𝐨𝐮𝐫 𝐣𝐨𝐢𝐧 𝐫𝐞𝐪𝐮𝐞𝐬𝐭 𝐡𝐚𝐬 𝐛𝐞𝐞𝐧 𝐚𝐜𝐜𝐞𝐩𝐭𝐞𝐝.\n"
            f"𝐍𝐨𝐰 𝐲𝐨𝐮 𝐜𝐚𝐧 𝐞𝐧𝐣𝐨𝐲 𝐚𝐥𝐥 𝐭𝐡𝐞 𝐮𝐩𝐝𝐚𝐭𝐞𝐬 𝐨𝐟 <b>𝐁𝐎𝐓 𝐀𝐋𝐋 𝐔𝐏𝐃𝐀𝐓𝐄</b>!"
        )
        bot.send_message(target_id, approve_text, reply_markup=get_extra_buttons(include_channel=True))
        log_bot_send(target_id, "approve_dm", approve_text)
        bot.reply_to(message, f"<b>Approved:</b> <code>{target_id}</code>")
    except Exception as e:
        bot.reply_to(message, f"<b>Error:</b> <code>{e}</code>")


# ---------------- OWNER BROADCAST + SEEN TRACKER ----------------
@bot.message_handler(commands=["broadcast"])
def broadcast_message(message):
    if not is_owner(message.from_user.id):
        return

    text = message.text.replace("/broadcast", "", 1).strip()
    if not text:
        bot.reply_to(message, "<b>Usage:</b> <code>/broadcast Your message here</code>")
        return

    users = [u for u in get_all_users() if not is_owner(u)]
    now_ts = int(time.time())

    cursor.execute(
        "INSERT INTO broadcasts (message_text, total_targets, created_at) VALUES (?, ?, ?)",
        (text, len(users), now_ts),
    )
    broadcast_id = cursor.lastrowid
    conn.commit()

    sent_count = 0
    failed_count = 0

    for uid in users:
        try:
            bot.send_message(
                uid,
                f"<b>📢 𝐔𝐩𝐝𝐚𝐭𝐞:</b>\n\n{text}",
                reply_markup=get_broadcast_buttons(broadcast_id),
            )
            cursor.execute(
                """
                INSERT OR REPLACE INTO broadcast_deliveries
                (broadcast_id, user_id, status, seen, seen_at)
                VALUES (?, ?, 'sent', 0, NULL)
                """,
                (broadcast_id, uid),
            )
            log_bot_send(uid, f"broadcast#{broadcast_id}", text)
            sent_count += 1
        except Exception:
            cursor.execute(
                """
                INSERT OR REPLACE INTO broadcast_deliveries
                (broadcast_id, user_id, status, seen, seen_at)
                VALUES (?, ?, 'failed', 0, NULL)
                """,
                (broadcast_id, uid),
            )
            failed_count += 1
    conn.commit()

    bot.reply_to(
        message,
        f"<b>📊 𝐁𝐫𝐨𝐚𝐝𝐜𝐚𝐬𝐭 𝐑𝐞𝐩𝐨𝐫𝐭 (#{broadcast_id})</b>\n\n"
        f"✅ <b>Delivered (API OK):</b> {sent_count}\n"
        f"❌ <b>Not Delivered / Blocked:</b> {failed_count}\n"
        f"👁 <b>Seen:</b> 0 / {sent_count}\n"
        f"⏳ <b>Pending:</b> {sent_count}",
        reply_markup=get_owner_broadcast_tracker_button(broadcast_id),
    )


def build_seen_report(broadcast_id):
    cursor.execute(
        "SELECT message_text, created_at FROM broadcasts WHERE broadcast_id = ?",
        (broadcast_id,),
    )
    bc = cursor.fetchone()
    if not bc:
        return None

    _, created_at = bc
    now_ts = int(time.time())

    cursor.execute(
        "SELECT user_id, status, seen, seen_at FROM broadcast_deliveries WHERE broadcast_id = ?",
        (broadcast_id,),
    )
    rows = cursor.fetchall()

    sent_rows = [r for r in rows if r[1] == "sent"]
    seen_rows = [r for r in sent_rows if r[2] == 1]
    pending_rows = [r for r in sent_rows if r[2] == 0]

    lines = [
        f"<b>👁 𝐒𝐞𝐞𝐧 𝐓𝐫𝐚𝐜𝐤𝐞𝐫 — Broadcast #{broadcast_id}</b>\n",
        f"✅ <b>Sent:</b> {len(sent_rows)}",
        f"👀 <b>Seen:</b> {len(seen_rows)}",
        f"⏳ <b>Remaining / Pending:</b> {len(pending_rows)}\n",
    ]

    if seen_rows:
        lines.append("<b>Seen By:</b>")
        for uid, _, _, seen_at in seen_rows[:20]:
            elapsed = max(0, (seen_at or now_ts) - created_at)
            lines.append(f"• <code>{uid}</code> — {format_duration(elapsed)} mein dekha")

    if pending_rows:
        pending_ids = ", ".join(f"<code>{r[0]}</code>" for r in pending_rows[:15])
        lines.append(f"\n<b>Abhi Baaki:</b> {pending_ids}")

    return "\n".join(lines)


@bot.callback_query_handler(func=lambda call: call.data.startswith("seen_bc:"))
def handle_seen_callback(call):
    broadcast_id = int(call.data.split(":", 1)[1])
    uid = call.from_user.id
    now_ts = int(time.time())

    cursor.execute(
        """
        UPDATE broadcast_deliveries
        SET seen = 1, seen_at = COALESCE(seen_at, ?)
        WHERE broadcast_id = ? AND user_id = ?
        """,
        (now_ts, broadcast_id, uid),
    )
    conn.commit()
    bot.answer_callback_query(call.id, "✅ Seen recorded!")


@bot.callback_query_handler(func=lambda call: call.data.startswith("stats_bc:"))
def handle_stats_callback(call):
    if not is_owner(call.from_user.id):
        bot.answer_callback_query(call.id, "Owner only.", show_alert=True)
        return

    broadcast_id = int(call.data.split(":", 1)[1])
    report = build_seen_report(broadcast_id)
    if not report:
        bot.answer_callback_query(call.id, "Not found.", show_alert=True)
        return

    bot.send_message(
        call.from_user.id,
        report,
        reply_markup=get_owner_broadcast_tracker_button(broadcast_id),
    )
    bot.answer_callback_query(call.id, "📊 Updated")


@bot.message_handler(commands=["seen"])
def seen_cmd(message):
    if not is_owner(message.from_user.id):
        return

    parts = message.text.split()
    if len(parts) == 2 and parts[1].isdigit():
        broadcast_id = int(parts[1])
    else:
        cursor.execute("SELECT MAX(broadcast_id) FROM broadcasts")
        row = cursor.fetchone()
        broadcast_id = row[0] if row and row[0] else None

    if not broadcast_id:
        bot.reply_to(message, "Abhi koi broadcast nahi hua hai.")
        return

    report = build_seen_report(broadcast_id)
    bot.reply_to(
        message,
        report or "Not found.",
        reply_markup=get_owner_broadcast_tracker_button(broadcast_id),
    )


@bot.message_handler(commands=["sent_logs"])
def sent_logs_cmd(message):
    if not is_owner(message.from_user.id):
        return

    cursor.execute(
        "SELECT user_id, log_type, preview, created_at FROM bot_sent_logs ORDER BY id DESC LIMIT 20"
    )
    rows = cursor.fetchall()
    if not rows:
        bot.reply_to(message, "Abhi koi sent log nahi hai.")
        return

    lines = ["<b>📤 Bot Sent Logs</b>\n"]
    for uid, ltype, preview, ts in rows:
        clean = preview.replace("<", "&lt;").replace(">", "&gt;")
        lines.append(f"• <code>{uid}</code> [{ltype}] ({ts}): {clean}")
    bot.reply_to(message, "\n".join(lines))


@bot.message_handler(commands=["issues"])
def view_issues(message):
    if not is_owner(message.from_user.id):
        return

    cursor.execute(
        "SELECT user_id, username, message_text, created_at FROM user_issues ORDER BY id DESC LIMIT 15"
    )
    rows = cursor.fetchall()
    if not rows:
        bot.reply_to(message, "Abhi koi problem/issue save nahi hua hai.")
        return

    lines = ["<b>📝 Recent User Problems / Chats</b>\n"]
    for uid, uname, msg_txt, ts in rows:
        clean_txt = msg_txt.replace("<", "&lt;").replace(">", "&gt;")
        lines.append(f"• <code>{uid}</code> (@{uname}) [{ts}]: {clean_txt[:120]}")

    bot.reply_to(message, "\n".join(lines))


# ---------------- GENERAL CHAT HANDLER ----------------
@bot.message_handler(func=lambda m: m.chat.type == "private" and m.text)
def smart_chat(message):
    user = message.from_user
    if is_owner(user.id):
        return

    add_user(user.id)
    text = message.text.strip()

    problem_triggers = [
        "pareshan", "problem", "issue", "dikkat", "error", "bug",
        "payment", "refund", "help", "madad", "stuck", "tension",
    ]
    if any(k in text.lower() for k in problem_triggers) or len(text) > 35:
        save_issue(user.id, user.username, text)

    reply = pick_reply(text, user.id)
    # Normal chat mein channel button spam nahi — sirf Contact Owner
    bot.reply_to(message, reply, reply_markup=get_contact_only_button())
    log_bot_send(user.id, "auto_reply", reply)


if __name__ == "__main__":
    threading.Thread(target=run_keep_alive, daemon=True).start()
    print("BOT ALL UPDATE running 24/7...")
    while True:
        try:
            bot.infinity_polling(
                allowed_updates=["message", "chat_join_request", "callback_query"],
                timeout=30,
                long_polling_timeout=25,
            )
        except Exception as e:
            print(f"Polling error, retrying in 5s: {e}")
            time.sleep(5)
