import asyncio
import logging
import os
import sqlite3
import aiosqlite
from datetime import datetime, timedelta
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Bot
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
from telegram.constants import ParseMode
import yt_dlp
import pytz
from dotenv import load_dotenv

# .env faylidan token o'qish
load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "7196538879:AAEhJOoVz6EEEhAMZ8zvvj5vYNjfLndyUg0")
ADMIN_IDS = [int(id.strip()) for id in os.getenv("ADMIN_IDS", "").split("7196538879,") if id.strip()]

# Log konfiguratsiyasi
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Ma'lumotlar bazasi bilan ishlash
class Database:
    def __init__(self, db_path="bot_database.db"):
        self.db_path = db_path
        self.init_db()
    
    def init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Foydalanuvchilar jadvali
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    full_name TEXT,
                    joined_date TIMESTAMP,
                    downloads_count INTEGER DEFAULT 0,
                    referrals_count INTEGER DEFAULT 0,
                    referred_by INTEGER,
                    referral_code TEXT UNIQUE
                )
            ''')
            
            # Yuklab olishlar tarixi
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS downloads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    file_type TEXT,
                    source TEXT,
                    download_date TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users (user_id)
                )
            ''')
            
            # Referral tizimi
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS referrals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    referrer_id INTEGER,
                    referred_id INTEGER,
                    referral_date TIMESTAMP,
                    FOREIGN KEY (referrer_id) REFERENCES users (user_id),
                    FOREIGN KEY (referred_id) REFERENCES users (user_id)
                )
            ''')
            
            # Adminlar ro'yxati
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS 
s (
                    user_id INTEGER PRIMARY KEY,
                    added_date TIMESTAMP
                )
            ''')
            
            conn.commit()
    
    async def add_user(self, user_id: int, username: str, full_name: str, referred_by: Optional[int] = None):
        async with aiosqlite.connect(self.db_path) as db:
            referral_code = f"ref{user_id}{int(datetime.now().timestamp()) % 10000}"
            
            await db.execute('''
                INSERT OR IGNORE INTO users (user_id, username, full_name, joined_date, referral_code)
                VALUES (?, ?, ?, ?, ?)
            ''', (user_id, username, full_name, datetime.now(), referral_code))
            
            if referred_by:
                await db.execute('''
                    UPDATE users SET referred_by = ? WHERE user_id = ?
                ''', (referred_by, user_id))
                
                # Referrerning referrals_count ni yangilash
                await db.execute('''
                    UPDATE users SET referrals_count = referrals_count + 1 
                    WHERE user_id = ?
                ''', (referred_by,))
                
                # Referrals jadvaliga qo'shish
                await db.execute('''
                    INSERT INTO referrals (referrer_id, referred_id, referral_date)
                    VALUES (?, ?, ?)
                ''', (referred_by, user_id, datetime.now()))
            
            await db.commit()
    
    async def add_download(self, user_id: int, file_type: str, source: str):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute('''
                INSERT INTO downloads (user_id, file_type, source, download_date)
                VALUES (?, ?, ?, ?)
            ''', (user_id, file_type, source, datetime.now()))
            
            # Foydalanuvchining downloads_count ni yangilash
            await db.execute('''
                UPDATE users SET downloads_count = downloads_count + 1 
                WHERE user_id = ?
            ''', (user_id,))
            
            await db.commit()
    
    async def get_user_stats(self, user_id: int) -> Dict:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute('''
                SELECT downloads_count, referrals_count, referral_code
                FROM users WHERE user_id = ?
            ''', (user_id,))
            result = await cursor.fetchone()
            
            if result:
                return {
                    'downloads_count': result[0] or 0,
                    'referrals_count': result[1] or 0,
                    'referral_code': result[2]
                }
            return {'downloads_count': 0, 'referrals_count': 0, 'referral_code': ''}
    
    async def get_bot_stats(self) -> Dict:
        async with aiosqlite.connect(self.db_path) as db:
            # Umumiy foydalanuvchilar
            cursor = await db.execute('SELECT COUNT(*) FROM users')
            total_users = (await cursor.fetchone())[0]
            
            # Bugun qo'shilganlar
            today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
            cursor = await db.execute('SELECT COUNT(*) FROM users WHERE joined_date >= ?', (today,))
            today_users = (await cursor.fetchone())[0]
            
            # Haftalik qo'shilganlar
            week_ago = datetime.now() - timedelta(days=7)
            cursor = await db.execute('SELECT COUNT(*) FROM users WHERE joined_date >= ?', (week_ago,))
            weekly_users = (await cursor.fetchone())[0]
            
            # Oylik qo'shilganlar
            month_ago = datetime.now() - timedelta(days=30)
            cursor = await db.execute('SELECT COUNT(*) FROM users WHERE joined_date >= ?', (month_ago,))
            monthly_users = (await cursor.fetchone())[0]
            
            # Yuklab olishlar soni
            cursor = await db.execute('SELECT COUNT(*) FROM downloads')
            total_downloads = (await cursor.fetchone())[0]
            
            return {
                'total_users': total_users,
                'today_users': today_users,
                'weekly_users': weekly_users,
                'monthly_users': monthly_users,
                'total_downloads': total_downloads
            }
    
    async def get_top_users(self, limit: int = 10) -> List[Tuple]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute('''
                SELECT user_id, username, full_name, downloads_count 
                FROM users 
                ORDER BY downloads_count DESC 
                LIMIT ?
            ''', (limit,))
            return await cursor.fetchall()
    
    async def get_top_referrals(self, limit: int = 10) -> List[Tuple]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute('''
                SELECT user_id, username, full_name, referrals_count 
                FROM users 
                ORDER BY referrals_count DESC 
                LIMIT ?
            ''', (limit,))
            return await cursor.fetchall()
    
    async def get_user_by_referral_code(self, referral_code: str) -> Optional[int]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute('SELECT user_id FROM users WHERE referral_code = ?', (referral_code,))
            result = await cursor.fetchone()
            return result[0] if result else None
    
    async def is_admin(self, user_id: int) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute('SELECT 1 FROM admins WHERE user_id = ?', (user_id,))
            result = await cursor.fetchone()
            return result is not None or user_id in ADMIN_IDS

# Database obyektini yaratish
db = Database()

# Video yuklovchi klass
class MediaDownloader:
    @staticmethod
    async def download_video(url: str) -> Tuple[Optional[str], Optional[str]]:
        """Videoni yuklab olish"""
        ydl_opts = {
            'format': 'best',
            'quiet': True,
            'no_warnings': True,
            'outtmpl': '%(title)s.%(ext)s',
        }
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                filename = ydl.prepare_filename(info)
                
                # Agar video bo'lsa, audio formatsini ham yuklash imkoniyati
                return filename, info.get('title', 'Video')
        except Exception as e:
            logger.error(f"Video yuklashda xato: {e}")
            return None, None
    
    @staticmethod
    async def download_audio(url: str) -> Tuple[Optional[str], Optional[str]]:
        """Audioni yuklab olish"""
        ydl_opts = {
            'format': 'bestaudio/best',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
            'quiet': True,
            'no_warnings': True,
            'outtmpl': '%(title)s.%(ext)s',
        }
        
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
                filename = ydl.prepare_filename(info).rsplit('.', 1)[0] + '.mp3'
                return filename, info.get('title', 'Audio')
        except Exception as e:
            logger.error(f"Audio yuklashda xato: {e}")
            return None, None

# Botni boshlash
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    referral_code = None
    
    # Referral kodni tekshirish
    if context.args:
        referral_code = context.args[0]
    
    # Foydalanuvchini bazaga qo'shish
    referred_by = None
    if referral_code:
        referred_by = await db.get_user_by_referral_code(referral_code)
    
    await db.add_user(user.id, user.username, user.full_name, referred_by)
    
    # Start xabari
    welcome_text = f"""
🤖 *Salom {user.full_name}!*

Men turli saytlardan video va musiqa yuklab beruvchi botman.

📥 *Menga quyidagilarni yuborishingiz mumkin:*
• YouTube videolari
• Instagram video va reels
• TikTok videolari
• Facebook videolari
• Twitter videolari
• Va boshqa ko'plab saytlar

🎵 *Musiqani yuklash uchun*: /audio <link>
📹 *Videoni yuklash uchun*: /video <link>

📊 *Shaxsiy statistika*: /stats
🔗 *Referral havolangiz*: /referral
🏆 *Top reyting*: /top

👨‍💻 *Admin paneli*: /panel
🆔 *ID olish*: /id
🆘 *Yordam*: /help
    """
    
    keyboard = [
        [InlineKeyboardButton("📥 Video Yuklash", callback_data="help_video"),
         InlineKeyboardButton("🎵 Audio Yuklash", callback_data="help_audio")],
        [InlineKeyboardButton("📊 Statistika", callback_data="stats"),
         InlineKeyboardButton("🔗 Referral", callback_data="referral")],
        [InlineKeyboardButton("🏆 Top Reyting", callback_data="top"),
         InlineKeyboardButton("🆘 Yordam", callback_data="help")]
    ]
    
    if await db.is_admin(user.id):
        keyboard.append([InlineKeyboardButton("👨‍💻 Admin Panel", callback_data="admin_panel")])
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(welcome_text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    help_text = """
🆘 *Botdan foydalanish bo'yicha ko'rsatma*

📹 *Video yuklash*:
1. Video linkini yuboring
2. Yoki /video <link> buyrug'ini ishlating

🎵 *Audio yuklash*:
1. /audio <link> buyrug'ini ishlating

📊 *Statistika*:
• /stats - Shaxsiy statistika
• /top - Top reyting

🔗 *Referral tizimi*:
• /referral - Referral havolangiz
• Do'stlaringizni taklif qiling va ball to'plang

📝 *Boshqa buyruqlar*:
• /start - Botni qayta ishga tushirish
• /id - ID raqamingizni olish
• /help - Yordam

👨‍💻 *Admin paneli*: /panel (faqat adminlar uchun)
    """
    
    await update.message.reply_text(help_text, parse_mode=ParseMode.MARKDOWN)

async def id_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    chat = update.effective_chat
    
    text = f"""
🆔 *ID ma'lumotlari:*

👤 *Sizning ID:* `{user.id}`
📝 *Ismingiz:* {user.full_name}
📛 *Username:* @{user.username if user.username else "Yo'q"}

💬 *Chat ID:* `{chat.id}`
📋 *Chat turi:* {chat.type}
    """
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_stats = await db.get_user_stats(user.id)
    bot_stats = await db.get_bot_stats()
    
    text = f"""
📊 *Statistika*

👤 *Shaxsiy:*
• Yuklab olishlar: {user_stats['downloads_count']}
• Takliflar: {user_stats['referrals_count']}
• Referral kodingiz: `{user_stats['referral_code']}`

🤖 *Bot umumiy:*
• Foydalanuvchilar: {bot_stats['total_users']}
• Bugun qo'shilgan: {bot_stats['today_users']}
• Haftalik: {bot_stats['weekly_users']}
• Oylik: {bot_stats['monthly_users']}
• Yuklab olishlar: {bot_stats['total_downloads']}

🔗 Referral havola: t.me/{(await context.bot.get_me()).username}?start={user_stats['referral_code']}
    """
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

async def referral_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_stats = await db.get_user_stats(user.id)
    bot_username = (await context.bot.get_me()).username
    
    referral_link = f"https://t.me/{bot_username}?start={user_stats['referral_code']}"
    
    text = f"""
🔗 *Referral tizimi*

Taklif qilish uchun havola:
{referral_link}

📝 *Ko'rsatmalar:*
1. Yuqoridagi havolani do'stlaringizga yuboring
2. Ular botni ishga tushirganda siz ball olasiz
3. Ko'proq taklif qiling, ko'proq ball to'plang

📊 *Sizning ballaringiz:* {user_stats['referrals_count']}
🏆 Top referral bo'yicha reytingni /top buyrug'i bilan ko'rishingiz mumkin
    """
    
    keyboard = [[InlineKeyboardButton("📤 Havolani ulashish", url=f"https://t.me/share/url?url={referral_link}&text=Video va musiqa yuklovchi bot")]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

async def top_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    top_downloaders = await db.get_top_users(10)
    top_referrers = await db.get_top_referrals(10)
    
    text = "🏆 *TOP 10 REYTING*\n\n"
    
    text += "📥 *Eng ko'p yuklab olganlar:*\n"
    for i, (user_id, username, full_name, downloads) in enumerate(top_downloaders, 1):
        name = f"@{username}" if username else full_name
        text += f"{i}. {name}: {downloads} ta\n"
    
    text += "\n🔗 *Eng ko'p taklif qilganlar:*\n"
    for i, (user_id, username, full_name, referrals) in enumerate(top_referrers, 1):
        name = f"@{username}" if username else full_name
        text += f"{i}. {name}: {referrals} ta\n"
    
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

# Admin paneli
async def panel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    
    if not await db.is_admin(user.id):
        await update.message.reply_text("❌ Bu buyruq faqat adminlar uchun!")
        return
    
    text = """
👨‍💻 *Admin Panel*

Quyidagi tugmalardan birini tanlang:
    """
    
    keyboard = [
        [InlineKeyboardButton("📊 Statistika", callback_data="admin_stats")],
        [InlineKeyboardButton("📢 Guruhga xabar yuborish", callback_data="send_group")],
        [InlineKeyboardButton("📢 Kanalga xabar yuborish", callback_data="send_channel")],
        [InlineKeyboardButton("👥 Foydalanuvchilar ro'yxati", callback_data="list_users")],
        [InlineKeyboardButton("🔙 Asosiy menyu", callback_data="main_menu")]
    ]
    
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN, reply_markup=reply_markup)

# Video yuklash
async def download_video(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    url = None
    
    if context.args:
        url = ' '.join(context.args)
    elif update.message.text and not update.message.text.startswith('/'):
        url = update.message.text
    
    if not url:
        await update.message.reply_text("❌ Iltimos, video linkini yuboring!\nMisol: /video https://youtube.com/watch?v=...")
        return
    
    # Foydalanuvchini bazaga qo'shish (agar yo'q bo'lsa)
    await db.add_user(user.id, user.username, user.full_name)
    
    # Yuklash jarayoni
    message = await update.message.reply_text("📥 Video yuklanmoqda...")
    
    try:
        downloader = MediaDownloader()
        filename, title = await downloader.download_video(url)
        
        if filename and os.path.exists(filename):
            # Videoni yuborish
            with open(filename, 'rb') as video_file:
                await update.message.reply_video(
                    video=video_file,
                    caption=f"📹 {title}\n\n👤 @{user.username if user.username else user.full_name}",
                    parse_mode=ParseMode.MARKDOWN
                )
            
            # Yuklab olishni bazaga qo'shish
            await db.add_download(user.id, "video", url)
            
            # Faylni o'chirish
            os.remove(filename)
            
            # Xabarni yangilash
            await message.edit_text("✅ Video muvaffaqiyatli yuklandi!")
        else:
            await message.edit_text("❌ Video yuklashda xatolik yuz berdi. Iltimos, linkni tekshirib ko'ring.")
    
    except Exception as e:
        logger.error(f"Video yuklashda xato: {e}")
        await message.edit_text(f"❌ Xatolik: {str(e)}")

# Audio yuklash
async def download_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    url = None
    
    if context.args:
        url = ' '.join(context.args)
    elif update.message.text and not update.message.text.startswith('/'):
        url = update.message.text
    
    if not url:
        await update.message.reply_text("❌ Iltimos, audio linkini yuboring!\nMisol: /audio https://youtube.com/watch?v=...")
        return
    
    # Foydalanuvchini bazaga qo'shish (agar yo'q bo'lsa)
    await db.add_user(user.id, user.username, user.full_name)
    
    # Yuklash jarayoni
    message = await update.message.reply_text("🎵 Audio yuklanmoqda...")
    
    try:
        downloader = MediaDownloader()
        filename, title = await downloader.download_audio(url)
        
        if filename and os.path.exists(filename):
            # Audioni yuborish
            with open(filename, 'rb') as audio_file:
                await update.message.reply_audio(
                    audio=audio_file,
                    caption=f"🎵 {title}\n\n👤 @{user.username if user.username else user.full_name}",
                    parse_mode=ParseMode.MARKDOWN
                )
            
            # Yuklab olishni bazaga qo'shish
            await db.add_download(user.id, "audio", url)
            
            # Faylni o'chirish
            os.remove(filename)
            
            # Xabarni yangilash
            await message.edit_text("✅ Audio muvaffaqiyatli yuklandi!")
        else:
            await message.edit_text("❌ Audio yuklashda xatolik yuz berdi. Iltimos, linkni tekshirib ko'ring.")
    
    except Exception as e:
        logger.error(f"Audio yuklashda xato: {e}")
        await message.edit_text(f"❌ Xatolik: {str(e)}")

# Callback query handler
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    user = update.effective_user
    
    if query.data == "help_video":
        text = "📹 *Video yuklash:*\n\n1. Video linkini yuboring\n2. Yoki /video <link> buyrug'ini ishlating\n\n❓ Qo'llab-quvvatlanadigan saytlar: YouTube, Instagram, TikTok, Facebook, Twitter va boshqalar"
        await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    
    elif query.data == "help_audio":
        text = "🎵 *Audio yuklash:*\n\n1. /audio <link> buyrug'ini ishlating\n\n❓ Qo'llab-quvvatlanadigan saytlar: YouTube, Instagram, TikTok, Facebook, Twitter va boshqalar"
        await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    
    elif query.data == "stats":
        user_stats = await db.get_user_stats(user.id)
        bot_stats = await db.get_bot_stats()
        
        text = f"""
📊 *Statistika*

👤 *Shaxsiy:*
• Yuklab olishlar: {user_stats['downloads_count']}
• Takliflar: {user_stats['referrals_count']}

🤖 *Bot umumiy:*
• Foydalanuvchilar: {bot_stats['total_users']}
• Yuklab olishlar: {bot_stats['total_downloads']}
        """
        await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    
    elif query.data == "referral":
        user_stats = await db.get_user_stats(user.id)
        bot_username = (await context.bot.get_me()).username
        referral_link = f"https://t.me/{bot_username}?start={user_stats['referral_code']}"
        
        text = f"🔗 *Referral havolangiz:*\n\n{referral_link}\n\n📊 Takliflar soni: {user_stats['referrals_count']}"
        await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    
    elif query.data == "top":
        await top_command(update, context)
    
    elif query.data == "help":
        await help_command(update, context)
    
    elif query.data == "admin_panel":
        if await db.is_admin(user.id):
            await panel_command(update, context)
        else:
            await query.edit_message_text("❌ Bu tugma faqat adminlar uchun!")
    
    elif query.data == "admin_stats":
        if await db.is_admin(user.id):
            bot_stats = await db.get_bot_stats()
            text = f"""
📊 *Admin statistika:*

👥 Foydalanuvchilar: {bot_stats['total_users']}
📥 Yuklab olishlar: {bot_stats['total_downloads']}
📈 Bugun qo'shilgan: {bot_stats['today_users']}
📈 Haftalik o'sish: {bot_stats['weekly_users']}
📈 Oylik o'sish: {bot_stats['monthly_users']}
            """
            await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    
    elif query.data == "send_group":
        if await db.is_admin(user.id):
            context.user_data['awaiting_group_message'] = True
            context.user_data['message_type'] = 'group'
            await query.edit_message_text("📝 Guruhga yubormoqchi bo'lgan xabaringizni yuboring:")
    
    elif query.data == "send_channel":
        if await db.is_admin(user.id):
            context.user_data['awaiting_channel_message'] = True
            context.user_data['message_type'] = 'channel'
            await query.edit_message_text("📝 Kanalga yubormoqchi bo'lgan xabaringizni yuboring:\n\n⚠️ Eslatma: Bot kanalda admin bo'lishi kerak!")
    
    elif query.data == "list_users":
        if await db.is_admin(user.id):
            # Bu yerda foydalanuvchilar ro'yxatini ko'rsatish mumkin
            # Ammo oddiy versiya uchun faqat statistika
            bot_stats = await db.get_bot_stats()
            text = f"👥 Jami foydalanuvchilar: {bot_stats['total_users']}\n\n📥 Yuklab olishlar: {bot_stats['total_downloads']}"
            await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    
    elif query.data == "main_menu":
        await start(update, context)

# Xabar yuborish
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    
    # Agar admin xabar yuborish jarayonida bo'lsa
    if context.user_data.get('awaiting_group_message') or context.user_data.get('awaiting_channel_message'):
        message_type = context.user_data.get('message_type')
        message_text = update.message.text
        
        if message_type == 'group':
            # Bu yerda guruhlarga xabar yuborish logikasi
            # Aslida, bot qaysi guruhlarda borligini saqlash kerak
            # Ammo soddalik uchun:
            await update.message.reply_text("⚠️ Guruhlarga xabar yuborish funksiyasi sozlanishi kerak. Har bir guruh ID sini ma'lumotlar bazasiga saqlash kerak.")
        
        elif message_type == 'channel':
            await update.message.reply_text("⚠️ Kanallarga xabar yuborish funksiyasi sozlanishi kerak. Har bir kanal ID sini ma'lumotlar bazasiga saqlash kerak.")
        
        # Holatni tozalash
        context.user_data.pop('awaiting_group_message', None)
        context.user_data.pop('awaiting_channel_message', None)
        context.user_data.pop('message_type', None)
        
        return
    
    # Oddiy xabarlarni video sifatida qabul qilish
    url = update.message.text
    if url and ('http://' in url or 'https://' in url):
        await download_video(update, context)

# Xatolik handler
async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logger.error(f"Xatolik: {context.error}")
    
    if update and update.effective_message:
        await update.effective_message.reply_text("❌ Xatolik yuz berdi. Iltimos, keyinroq urinib ko'ring.")

# Asosiy funksiya
def main():
    # Botni yaratish
    application = Application.builder().token(TOKEN).build()
    
    # Command handlerlar
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CommandHandler("id", id_command))
    application.add_handler(CommandHandler("stats", stats_command))
    application.add_handler(CommandHandler("referral", referral_command))
    application.add_handler(CommandHandler("top", top_command))
    application.add_handler(CommandHandler("panel", panel_command))
    application.add_handler(CommandHandler("video", download_video))
    application.add_handler(CommandHandler("audio", download_audio))
    
    # Callback query handler
    application.add_handler(CallbackQueryHandler(button_handler))
    
    # Message handler
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    # Xatolik handler
    application.add_error_handler(error_handler)
    
    # Botni ishga tushirish
    print("Bot ishga tushdi...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()