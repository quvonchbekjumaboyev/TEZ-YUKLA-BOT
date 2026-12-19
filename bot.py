# -*- coding: utf-8 -*-
"""
TEZ YUKLA - Telegram media downloader bot
Python 3.14 + aiogram 3.x + aiosqlite + yt-dlp + FFmpeg
Majburiy obuna paneli va video osti Inline tugmalari qo'llab-quvvatlanadi.

Ishga tushirish (PowerShell):  py -3.14 bot.py
Ishga tushirishdan oldin .env faylini to'ldiring va FFmpeg'ni PATH'ga qo'shing.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramUnauthorizedError,
)
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    ChatMemberUpdated,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardRemove,
)
from aiogram.utils.chat_action import ChatActionSender
from aiogram.utils.token import TokenValidationError
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError


# -----------------------------------------------------------------------------
# Log, .env va sozlamalar
# -----------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("tez_yukla")


def load_env_file(path: str = ".env") -> None:
    """.env faylini bot.py joylashgan papkadan xavfsiz o'qiydi."""
    # utf-8-sig fayl boshidagi Windows UTF-8 BOM belgisini ham olib tashlaydi.
    env_path = Path(__file__).resolve().parent / path
    if not env_path.is_file():
        logger.warning(".env fayli topilmadi: %s", env_path)
        return

    try:
        for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().lstrip("\ufeff")
            value = value.strip().strip('"').strip("'")
            if key and value:
                # Ushbu loyiha tokenni .env faylidan boshqaradi. Shu sababli
                # avvalgi PowerShell sessiyasida qolgan BOT_TOKEN bo'lsa ham,
                # .env dagi qiymat ustuvor bo'ladi. Boshqa env qiymatlari esa
                # tashqi muhitdan berilgan bo'lsa saqlanadi.
                if key == "BOT_TOKEN" or not os.environ.get(key):
                    os.environ[key] = value
    except OSError:
        logger.exception(".env faylini o'qib bo'lmadi")


load_env_file()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
try:
    ADMIN_ID = int(os.getenv("ADMIN_ID", "8872934882"))
except ValueError:
    ADMIN_ID = 8872934882


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        logger.warning("%s noto'g'ri. Standart qiymat ishlatiladi.", name)
        return default


DB_PATH = os.getenv("DATABASE_PATH", "tez_yukla.db")
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR", "downloads"))
MAX_FILE_SIZE = min(
    max(1_000_000, env_int("MAX_FILE_SIZE", 50_000_000)),
    50_000_000,
)
MAX_CONCURRENT_DOWNLOADS = max(
    1,
    min(5, env_int("MAX_CONCURRENT_DOWNLOADS", 2)),
)
DOWNLOAD_TIMEOUT = max(60, env_int("DOWNLOAD_TIMEOUT", 600))
UPLOAD_TIMEOUT = max(60, env_int("UPLOAD_TIMEOUT", 300))
MAX_QUEUE_SIZE = max(5, env_int("MAX_QUEUE_SIZE", 30))
# Fragmentlar parallel yuklanadi. N4020 kabi kuchsiz kompyuterlar uchun
# 6 ta oqim yetarli; 8 dan oshirmaymiz, aks holda tarmoq/CPU ortiqcha yuklanadi.
YTDLP_FRAGMENT_CONCURRENCY = max(
    2, min(8, env_int("YTDLP_FRAGMENT_CONCURRENCY", 6))
)
YTDLP_SOCKET_TIMEOUT = max(
    10, min(45, env_int("YTDLP_SOCKET_TIMEOUT", 20))
)
YTDLP_RETRIES = max(1, min(4, env_int("YTDLP_RETRIES", 2)))
UPLOAD_CHUNK_SIZE = 512 * 1024
FFMPEG_LOCATION = os.getenv("FFMPEG_LOCATION", "").strip() or None

VIDEO_HEIGHTS = (720, 480, 360)
AUDIO_BITRATE_KBPS = 192
TOO_LARGE_MARK = "tez_yukla_file_too_large"
TEMP_PREFIX = "tez_yukla_"

# Har bir qabul qilingan media so'rovi uchun chatga yuboriladigan
# vaqtinchalik, bitta random emoji. Takrorlar ataylab olib tashlangan.
# Kengaytirilgan emoji tanlovi. Har bir so'rovda faqat BITTA emoji yuboriladi.
# dict.fromkeys takrorlarni olib tashlaydi, ketma-ket tanlovni rang-barang qiladi.
RANDOM_EMOJIS = tuple(dict.fromkeys("""
👌 👍 🤬 😒 😘 💕 ❤️ 😊 😁 🔥 🚀 😀 😂 🤣 😍 🥰 😎 🤩 🥳 😇 🤗 🤭 🫣 😜 🤪 😝 🤓 🧐 🤠 🥸 😏 😴 🤤 😋 🥹 😭 🤯 🥶 🥵 🤡 👻 💀 👽 🤖 🎃
🫠 🫡 🫥 🫤 🙃 😐 😑 😶 😶‍🌫️ 😮‍💨 😵 😵‍💫 🤐 🫢 🤫 🫨 🤧 😷 🤒 🤕 🤑 😬 😃 😄 😅 😆 😉 😊 😋 😛 😚 😙 😗 😶‍🌫️
❤️ 🧡 💛 💚 💙 💜 🖤 🤍 🤎 💖 💗 💓 💞 💘 💝 💟 ❣️ 💔 ❤️‍🔥 ❤️‍🩹 💌 💋 🩷 🩵 🩶
👍 👎 👌 🤌 🤏 ✌️ 🤞 🤟 🤘 🤙 👏 🙌 👐 🤲 🙏 💪 🫶 👀 👁️ 🧠 🫀 🦾 👋 🤚 🖐️ ✋ 🫱 🫲 🫳 🫴 🫰 👊 ✊ 🤛 🤜 🤝 🦶 🦵 👂 👃 👄 🫦
🔥 ⚡ ✨ 🌟 ⭐ 💫 ☀️ 🌙 🌈 ☁️ ❄️ 🌊 🌹 🌷 🌻 🌺 🌸 🌼 🍀 🌴 🌵 🌲 🌳 🍁 🍂 🍃 🌾 🌿 🪴 🪻 🪷 🌱 🌍 🌎 🌏 🌋 🏔️ ⛰️ 🏖️ 🏝️ 🌅 🌄 🌠 🌌 🌧️ ⛈️ 🌩️ 🌪️ 🌫️ 🌬️ ☔
🚀 🛸 🚗 🏎️ 🏍️ ✈️ 🚁 🚢 🏆 🥇 🎯 🎮 🎧 📱 💻 💎 💰 💵 🎁 🎉 🎊 🚕 🚙 🚌 🚎 🏍️ 🚲 🛴 🛵 🚓 🚑 🚒 🚚 🚜 🚂 🚆 🚄 🚅 🚇 🚉 🚢 ⛵ 🛶 🛩️ 🚀 🛰️ 🛎️ 🏰 🗼 🗽 🌉 🎡 🎢 🎠
✅ ❌ ❓ ❗ ⚠️ 🚫 🔞 ♻️ 💯 💥 💢 💬 💭 💤 📌 📍 🔔 🔒 🔑 🔗 🆗 🆕 🆙 🆒 🆓 🆘 🆚 🔝 🔜 🔛 🔚 🔙 ⏳ ⌛ ⏰ ⏱️ ⏲️ 🕰️ 📣 📢 🗯️ 💡 🔥 🧨 🪄 🪅 🪩
🐱 🐶 🦁 🐯 🐺 🦊 🐻 🐼 🐸 🐵 🦋 🐬 🦈 🦅 🦉 🐍 🐢 🐲 🦄 🐭 🐹 🐰 🐻‍❄️ 🐨 🐷 🐮 🐗 🐴 🫎 🦓 🦒 🦌 🦬 🦏 🦛 🐘 🦣 🐫 🐪 🦙 🦘 🦥 🦦 🦨 🦡 🐿️ 🦔 🐔 🐣 🐤 🐥 🐦 🐧 🕊️ 🦆 🦢 🦩 🦚 🦜 🪿 🐝 🪲 🐞 🦗 🪳 🕷️ 🦂 🐌 🪱 🦟 🪰 🪼 🪸 🐙 🦑 🦐 🦞 🦀
🍎 🍐 🍊 🍋 🍌 🍉 🍇 🍓 🫐 🍈 🍒 🍑 🥭 🍍 🥥 🥝 🍅 🍆 🥑 🥦 🥬 🥒 🌶️ 🫑 🌽 🥕 🫒 🧄 🧅 🥔 🍠 🥐 🥯 🍞 🥖 🧀 🥚 🍳 🥞 🧇 🥓 🍔 🍟 🍕 🌭 🥪 🌮 🌯 🥙 🧆 🍝 🍜 🍣 🍱 🍛 🍚 🍙 🍘 🍥 🥟 🍤 🍦 🍧 🍨 🍩 🍪 🎂 🍰 🧁 🍫 🍬 🍭 🍮 🍯 ☕ 🍵 🥤 🧋 🍹 🍺 🥨 🧈 🥗 🥘 🫕 🥫
⚽ 🏀 🏈 ⚾ 🥎 🎾 🏐 🏉 🥏 🎱 🪀 🏓 🏸 🥅 🏒 🏑 🥍 🏏 🪃 🏹 🥊 🥋 🛹 🛼 ⛸️ ⛷️ 🏂 🏋️ 🤼 🤸 ⛹️ 🤺 🏌️ 🏇 🧘 🚴 🚵 🏊 🤽 🧗 🏄 🤾 🏃 🚶 🕺 💃 🩰 🎿 🥌 🛷
🎼 🎵 🎶 🎤 🎧 🎹 🥁 🎷 🎺 🎸 🪕 🎻 🪗 🎬 🎥 📸 📷 🎞️ 📺 📻 🎙️ 🎛️ 🎚️ 🎨 🖌️ 🖍️ 🖊️ ✏️ 📚 📖 📝 🗞️ 📦 📫 📩 💌 🧸 🪁 🪀 🧩 ♟️ 🃏 🎲 🪅 🎭 🎪
""".split()))

MEDIA_CACHE_TTL_SECONDS = max(600, env_int("MEDIA_CACHE_TTL_SECONDS", 3600))
GROUP_INVITE_URL = "https://t.me/TezYukla08Bot?startgroup=true"

MEDIA_CAPTION = (
    "✅ Tayyor! Media sizga yuborildi.\n\n"
    "📥 @TezYukla08Bot orqali yuklab olindi 🚀"
)

DEFAULT_ALLOWED_DOMAINS = {
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "instagram.com",
    "tiktok.com",
    "vm.tiktok.com",
    "facebook.com",
    "fb.watch",
    "x.com",
    "twitter.com",
    "vimeo.com",
    "dailymotion.com",
    "soundcloud.com",
    "reddit.com",
    "twitch.tv",
}

_domains_from_env = os.getenv("ALLOWED_DOMAINS", "").strip()
if _domains_from_env:
    ALLOWED_DOMAINS = {
        item.strip().lower().lstrip(".")
        for item in _domains_from_env.split(",")
        if item.strip()
    }
else:
    ALLOWED_DOMAINS = DEFAULT_ALLOWED_DOMAINS

URL_START_RE = re.compile(r"^https?://", re.IGNORECASE)
URL_FIND_RE = re.compile(r"https?://\S+", re.IGNORECASE)
CHANNEL_LINK_RE = re.compile(
    r"^https?://(?:www\.)?(?:t|telegram)\.me/\S+$", re.IGNORECASE
)


# -----------------------------------------------------------------------------
# Yordamchi funksiyalar
# -----------------------------------------------------------------------------


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def one_line(value: object, limit: int = 80) -> str:
    text = str(value or "").replace("\n", " ").replace("\r", " ").strip()
    text = re.sub(r"\s+", " ", text)
    return text[:limit] if text else "Noma'lum"


def is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id == ADMIN_ID


def validate_media_url(text: str) -> tuple[bool, str]:
    """Faqat ruxsat etilgan ommabop media saytlar havolalarini qabul qiladi."""
    candidate = (text or "").strip()
    if not URL_START_RE.match(candidate):
        return False, "Havola https:// yoki http:// bilan boshlanishi kerak."

    # Bitta havola qabul qilinadi; xabar oxiridagi tinish belgisi olib tashlanadi.
    candidate = candidate.split()[0].rstrip(".,!?;:)]}")
    try:
        parsed = urlsplit(candidate)
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return False, "Havola formati noto'g'ri."

    if parsed.scheme.lower() not in {"http", "https"}:
        return False, "Faqat http yoki https havolalari qabul qilinadi."
    if not host or parsed.username or parsed.password:
        return False, "Havola formati noto'g'ri."
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        return False, "Bu turdagi manzil qabul qilinmaydi."

    try:
        ip_value = ipaddress.ip_address(host)
        if not ip_value.is_global:
            return False, "Ichki yoki maxsus IP manzillar qabul qilinmaydi."
    except ValueError:
        pass

    allowed = any(
        host == domain or host.endswith("." + domain)
        for domain in ALLOWED_DOMAINS
    )
    if not allowed:
        return False, (
            "Bu sayt hozircha qo'llab-quvvatlanmaydi. "
            "YouTube, Instagram, TikTok, Facebook, X, Vimeo, "
            "Dailymotion yoki SoundCloud havolasini yuboring."
        )

    return True, candidate


def ffmpeg_available() -> bool:
    if FFMPEG_LOCATION:
        location = Path(FFMPEG_LOCATION)
        if location.is_file():
            return True
        if location.is_dir() and (
            (location / "ffmpeg").is_file()
            or (location / "ffmpeg.exe").is_file()
        ):
            return True
    return shutil.which("ffmpeg") is not None


def format_bytes(value: int | None) -> str:
    if not value:
        return "0 MB"
    return f"{value / (1024 * 1024):.1f} MB"


def display_group_status(value: str) -> str:
    """Bazada saqlangan holatni admin panel uchun tushunarli ko'rinishga o'tkazadi."""
    mapping = {
        "egasi": "Egasi",
        "admin": "Administrator",
        "administrator": "Administrator",
        "a'zo": "A'zo",
        "member": "A'zo",
        "cheklangan": "Cheklangan",
        "restricted": "Cheklangan",
        "chiqarilgan": "Chiqarilgan",
        "kicked": "Chiqarilgan",
        "chiqib ketgan": "Tashlangan",
        "left": "Tashlangan",
    }
    return mapping.get(str(value or "").lower(), one_line(value, 25))


# -----------------------------------------------------------------------------
# Ma'lumotlar bazasi
# -----------------------------------------------------------------------------


class Database:
    def __init__(self, path: str):
        self.path = path
        self.connection: aiosqlite.Connection | None = None
        self.lock = asyncio.Lock()

    async def connect(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.connection = await aiosqlite.connect(self.path)
        self.connection.row_factory = aiosqlite.Row
        await self.connection.execute("PRAGMA journal_mode=WAL")
        await self.connection.execute("PRAGMA foreign_keys=ON")

        # Faqat CREATE TABLE IF NOT EXISTS ishlatiladi: mavjud jadval va
        # ma'lumotlar o'zgarmaydi. required_channels - yangi jadval.
        await self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                joined_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS "groups" (
                chat_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                bot_status TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS channels (
                chat_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                initial_subscribers INTEGER NOT NULL DEFAULT 0,
                goal INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS ads_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER NOT NULL,
                message_text TEXT NOT NULL,
                sent_count INTEGER NOT NULL DEFAULT 0,
                failed_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS video_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                url TEXT NOT NULL,
                success INTEGER NOT NULL DEFAULT 0,
                file_size INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audio_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                url TEXT NOT NULL,
                success INTEGER NOT NULL DEFAULT 0,
                file_size INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS required_channels (
                chat_id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                link TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        await self.connection.commit()
        logger.info("SQLite bazasi tayyor: %s", self.path)

    async def close(self) -> None:
        if self.connection is not None:
            await self.connection.close()
            self.connection = None

    def _conn(self) -> aiosqlite.Connection:
        if self.connection is None:
            raise RuntimeError("Ma'lumotlar bazasi ulanmagan")
        return self.connection

    async def register_user(self, user) -> None:
        async with self.lock:
            await self._conn().execute(
                """
                INSERT INTO users (
                    telegram_id, username, first_name, joined_at
                ) VALUES (?, ?, ?, ?)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    username = excluded.username,
                    first_name = excluded.first_name
                """,
                (
                    user.id,
                    user.username,
                    user.first_name or "",
                    now_iso(),
                ),
            )
            await self._conn().commit()

    async def update_group(self, update: ChatMemberUpdated) -> None:
        chat = update.chat
        if chat.type not in {"group", "supergroup"}:
            return

        status_obj = update.new_chat_member.status
        status_value = getattr(status_obj, "value", str(status_obj))
        status_map = {
            "creator": "egasi",
            "administrator": "admin",
            "member": "a'zo",
            "restricted": "cheklangan",
            "left": "chiqib ketgan",
            "kicked": "chiqarilgan",
        }
        status = status_map.get(status_value, status_value)

        async with self.lock:
            await self._conn().execute(
                """
                INSERT INTO "groups" (chat_id, title, bot_status, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    title = excluded.title,
                    bot_status = excluded.bot_status,
                    updated_at = excluded.updated_at
                """,
                (chat.id, chat.title or "Nomsiz guruh", status, now_iso()),
            )
            await self._conn().commit()

    async def add_channel(
        self,
        chat_id: int,
        title: str,
        initial_subscribers: int,
        goal: int,
    ) -> None:
        async with self.lock:
            await self._conn().execute(
                """
                INSERT INTO channels (
                    chat_id, title, initial_subscribers, goal, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    title = excluded.title,
                    initial_subscribers = excluded.initial_subscribers,
                    goal = excluded.goal,
                    updated_at = excluded.updated_at
                """,
                (chat_id, title, initial_subscribers, goal, now_iso()),
            )
            await self._conn().commit()

    async def remove_channel(self, chat_id: int) -> bool:
        async with self.lock:
            cursor = await self._conn().execute(
                "DELETE FROM channels WHERE chat_id = ?", (chat_id,)
            )
            await self._conn().commit()
            return cursor.rowcount > 0

    async def add_required_channel(
        self,
        chat_id: int,
        title: str,
        link: str,
    ) -> None:
        async with self.lock:
            await self._conn().execute(
                """
                INSERT INTO required_channels (chat_id, title, link, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    title = excluded.title,
                    link = excluded.link
                """,
                (chat_id, title, link, now_iso()),
            )
            await self._conn().commit()

    async def remove_required_channel(self, chat_id: int) -> bool:
        async with self.lock:
            cursor = await self._conn().execute(
                "DELETE FROM required_channels WHERE chat_id = ?", (chat_id,)
            )
            await self._conn().commit()
            return cursor.rowcount > 0

    async def required_channels(self):
        async with self.lock:
            cursor = await self._conn().execute(
                """
                SELECT chat_id, title, link, created_at
                FROM required_channels ORDER BY created_at ASC, chat_id ASC
                """
            )
            return await cursor.fetchall()

    async def add_download_stat(
        self,
        mode: str,
        user_id: int,
        url: str,
        success: bool,
        file_size: int,
    ) -> None:
        table = "audio_stats" if mode == "audio" else "video_stats"
        async with self.lock:
            await self._conn().execute(
                f"""
                INSERT INTO {table} (
                    user_id, url, success, file_size, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, url, int(success), file_size, now_iso()),
            )
            await self._conn().commit()

    async def add_ad_history(
        self,
        admin_id: int,
        message_text: str,
        sent_count: int,
        failed_count: int,
    ) -> None:
        async with self.lock:
            await self._conn().execute(
                """
                INSERT INTO ads_history (
                    admin_id, message_text, sent_count,
                    failed_count, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    admin_id,
                    message_text,
                    sent_count,
                    failed_count,
                    now_iso(),
                ),
            )
            await self._conn().commit()

    async def statistics(self) -> dict[str, int]:
        async with self.lock:
            cursor = await self._conn().execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM users) AS users,
                    (SELECT COUNT(*) FROM "groups") AS groups_count,
                    (SELECT COUNT(*) FROM channels) AS channels_count,
                    (SELECT COUNT(*) FROM required_channels) AS required_count,
                    (SELECT COUNT(*) FROM video_stats) AS videos,
                    (SELECT COUNT(*) FROM audio_stats) AS audios,
                    (SELECT COUNT(*) FROM ads_history) AS ads,
                    (SELECT COALESCE(SUM(sent_count), 0) FROM ads_history)
                        AS ad_sent,
                    (SELECT COALESCE(SUM(failed_count), 0) FROM ads_history)
                        AS ad_failed,
                    (SELECT COUNT(*) FROM video_stats WHERE success = 1)
                        AS videos_ok,
                    (SELECT COUNT(*) FROM audio_stats WHERE success = 1)
                        AS audios_ok
                """
            )
            row = await cursor.fetchone()
            return dict(row) if row else {}

    async def recent_users(self, limit: int = 20):
        async with self.lock:
            cursor = await self._conn().execute(
                """
                SELECT telegram_id, username, first_name, joined_at
                FROM users ORDER BY joined_at DESC LIMIT ?
                """,
                (limit,),
            )
            return await cursor.fetchall()

    async def recent_groups(self, limit: int = 30):
        async with self.lock:
            cursor = await self._conn().execute(
                """
                SELECT chat_id, title, bot_status, updated_at
                FROM "groups" ORDER BY updated_at DESC LIMIT ?
                """,
                (limit,),
            )
            return await cursor.fetchall()

    async def all_channels(self, limit: int = 50):
        async with self.lock:
            cursor = await self._conn().execute(
                """
                SELECT chat_id, title, initial_subscribers, goal, updated_at
                FROM channels ORDER BY updated_at DESC LIMIT ?
                """,
                (limit,),
            )
            return await cursor.fetchall()

    async def all_user_ids(self):
        async with self.lock:
            cursor = await self._conn().execute(
                "SELECT telegram_id FROM users ORDER BY joined_at ASC"
            )
            return await cursor.fetchall()


# -----------------------------------------------------------------------------
# FSM holatlari
# -----------------------------------------------------------------------------


class BroadcastStates(StatesGroup):
    waiting_text = State()


class AddChannelStates(StatesGroup):
    waiting_title = State()
    waiting_chat_id = State()
    waiting_initial_subscribers = State()
    waiting_goal = State()


class DeleteChannelStates(StatesGroup):
    waiting_target = State()


class AddRequiredStates(StatesGroup):
    waiting_title = State()
    waiting_chat_id = State()
    waiting_link = State()


class RemoveRequiredStates(StatesGroup):
    waiting_target = State()


CANCEL_HINT = "\n\nBekor qilish: /cancel"

# Admin oqimlari: har bir bosqich uchun holat va so'rov matni.
# "🔙 Orqaga" bosilganda oldingi bosqichga qaytiladi.
FLOWS: dict[str, dict] = {
    "channel": {
        "parent": "channels",
        "states": [
            AddChannelStates.waiting_title,
            AddChannelStates.waiting_chat_id,
            AddChannelStates.waiting_initial_subscribers,
            AddChannelStates.waiting_goal,
        ],
        "prompts": [
            "➕ KANAL QO'SHISH\n\n1/4. 📢 Kanal nomini yuboring." + CANCEL_HINT,
            "2/4. 🆔 Kanal ID raqamini yuboring.\nMasalan: -1001234567890"
            + CANCEL_HINT,
            "3/4. 👥 Boshlang'ich obunachilar sonini yuboring.\n"
            "Faqat raqam kiriting." + CANCEL_HINT,
            "4/4. 🎯 Maqsadli obunachilar sonini yuboring.\n"
            "Faqat raqam kiriting." + CANCEL_HINT,
        ],
    },
    "channel_del": {
        "parent": "channels",
        "states": [DeleteChannelStates.waiting_target],
        "prompts": [
            "🗑 KANALNI O'CHIRISH\n\n"
            "O'chirmoqchi bo'lgan kanalning ID raqamini yoki "
            "ro'yxatdagi tartib raqamini yuboring." + CANCEL_HINT
        ],
    },
    "req_add": {
        "parent": "req",
        "states": [
            AddRequiredStates.waiting_title,
            AddRequiredStates.waiting_chat_id,
            AddRequiredStates.waiting_link,
        ],
        "prompts": [
            "➕ MAJBURIY KANAL QO'SHISH\n\n1/3. 📢 Kanal nomini yuboring."
            + CANCEL_HINT,
            "2/3. 🆔 Kanal ID raqamini yuboring.\nMasalan: -1001234567890"
            + CANCEL_HINT,
            "3/3. 🔗 Kanal havolasini yuboring.\n"
            "Masalan: https://t.me/kanal_nomi" + CANCEL_HINT,
        ],
    },
    "req_del": {
        "parent": "req",
        "states": [RemoveRequiredStates.waiting_target],
        "prompts": [
            "🗑 MAJBURIY KANALNI O'CHIRISH\n\n"
            "O'chirmoqchi bo'lgan kanalning ID raqamini yoki "
            "ro'yxatdagi tartib raqamini yuboring." + CANCEL_HINT
        ],
    },
    "broadcast": {
        "parent": "home",
        "states": [BroadcastStates.waiting_text],
        "prompts": [
            "📣 REKLAMA YUBORISH\n\n"
            "Barcha ro'yxatdan o'tgan foydalanuvchilarga yuboriladigan "
            "matnni yuboring.\n\nBekor qilish: /cancel"
        ],
    },
}


def locate_flow(current_state: str | None) -> tuple[str | None, int]:
    for name, config in FLOWS.items():
        for index, state_obj in enumerate(config["states"]):
            if state_obj.state == current_state:
                return name, index
    return None, 0


# -----------------------------------------------------------------------------
# Admin klaviaturalari (inline tugmalar FAQAT admin panelda ishlatiladi)
# -----------------------------------------------------------------------------


def admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📊 Statistika", callback_data="admin:stats"
                ),
                InlineKeyboardButton(
                    text="👥 Foydalanuvchilar", callback_data="admin:users"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="👥 Guruhlar", callback_data="admin:groups"
                ),
                InlineKeyboardButton(
                    text="📢 Kanallar", callback_data="admin:channels"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📣 Reklama yuborish", callback_data="admin:broadcast"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⚙️ Majburiy obuna sozlamalari",
                    callback_data="admin:req",
                )
            ],
        ]
    )


def nav_row(back_callback: str = "admin:home") -> list[InlineKeyboardButton]:
    return [
        InlineKeyboardButton(text="🔙 Orqaga", callback_data=back_callback),
        InlineKeyboardButton(text="🏠 Bosh menyu", callback_data="admin:home"),
    ]


def nav_keyboard(back_callback: str = "admin:home") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[nav_row(back_callback)])


def channels_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Kanal qo'shish", callback_data="admin:add_channel"
                ),
                InlineKeyboardButton(
                    text="📋 Kanallar ro'yxati",
                    callback_data="admin:channels_list",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🗑 Kanalni o'chirish",
                    callback_data="admin:del_channel",
                )
            ],
            nav_row("admin:home"),
        ]
    )


def required_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="➕ Kanal qo'shish", callback_data="admin:req_add"
                ),
                InlineKeyboardButton(
                    text="🗑 Kanalni o'chirish", callback_data="admin:req_del"
                ),
            ],
            nav_row("admin:home"),
        ]
    )


def subscription_keyboard(channels: list, user_id: int) -> InlineKeyboardMarkup:
    """Majburiy kanallar uchun URL tugmalari va foydalanuvchiga bog'langan tasdiq."""
    rows = []
    for index, row in enumerate(channels, start=1):
        title = one_line(row["title"], 45)
        link = str(row["link"])
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"📢 {title or f'{index}-kanal'}",
                    url=link,
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text="✅ OBUNANI TASDIQLASH",
                callback_data=f"subscription:check:{user_id}",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def video_keyboard(media_token: str) -> InlineKeyboardMarkup:
    """Instagram namunasiga o'xshash, faqat video ostida ko'rinadigan tugmalar."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💾 Saqlash", callback_data=f"media:save:{media_token}")],
            [InlineKeyboardButton(text="📥 Qo'shiqni yuklab olish", callback_data=f"media:audio:{media_token}")],
            [InlineKeyboardButton(text="👉 Guruhga qo'shish", url=GROUP_INVITE_URL)],
        ]
    )


# -----------------------------------------------------------------------------
# Yuklab olish
# -----------------------------------------------------------------------------


class FileTooLargeError(Exception):
    def __init__(self, message: str = TOO_LARGE_MARK):
        super().__init__(message)


class FFmpegMissingError(Exception):
    pass


class MediaNotFoundError(Exception):
    pass


class DownloadCancelledError(Exception):
    pass


@dataclass
class DownloadResult:
    path: str
    size: int
    title: str
    duration: int | None
    width: int | None
    height: int | None


@dataclass
class CachedVideo:
    token: str
    owner_id: int
    url: str
    path: str
    directory: str
    title: str
    size: int
    expires_at: float


DOWNLOAD_SEMAPHORE = asyncio.Semaphore(MAX_CONCURRENT_DOWNLOADS)
USER_MODES: dict[int, str] = {}
ACTIVE_USERS: set[int] = set()
ACTIVE_MEDIA_ACTIONS: set[str] = set()
MEDIA_CACHE: dict[str, CachedVideo] = {}
QUEUE_COUNTER = {"waiting": 0}


def build_video_format(height: int, first_attempt: bool) -> str:
    """720p MP4 ustuvor; mos bo'lmasa mavjud eng yaxshi sifat tanlanadi."""
    last = "b" if first_attempt else "w"
    return (
        f"bv*[height<=?{height}][ext=mp4]+ba[ext=m4a]/"
        f"b[height<=?{height}][ext=mp4]/"
        f"bv*[height<=?{height}]+ba/"
        f"b[height<=?{height}]/"
        f"{last}"
    )


def make_progress_hook(mode: str, cancel_event: threading.Event):
    """Yuklash vaqtida hajmni taxminan tekshiradi va bekor qilishni qo'llaydi."""
    totals: dict[str, int] = {}
    limit = MAX_FILE_SIZE if mode == "video" else int(MAX_FILE_SIZE * 1.5)

    def hook(data: dict) -> None:
        if cancel_event.is_set():
            raise DownloadCancelledError("Yuklash bekor qilindi.")
        if data.get("status") not in {"downloading", "finished"}:
            return

        info = data.get("info_dict") or {}
        if mode == "audio":
            duration = info.get("duration")
            if duration and duration * AUDIO_BITRATE_KBPS * 125 > MAX_FILE_SIZE:
                raise FileTooLargeError()

        name = str(data.get("filename") or data.get("tmpfilename") or "")
        exact = data.get("total_bytes")
        estimate = data.get("total_bytes_estimate")
        if exact:
            size = int(exact)
        elif estimate:
            # Taxminiy qiymat noaniq bo'lgani uchun 10% zaxira beriladi.
            size = int(float(estimate) / 1.1)
        else:
            size = int(data.get("downloaded_bytes") or 0)

        totals[name] = max(totals.get(name, 0), size)
        if sum(totals.values()) > limit:
            raise FileTooLargeError()

    return hook


def build_ydl_options(
    mode: str,
    target_dir: str,
    height: int,
    first_attempt: bool,
    cancel_event: threading.Event,
) -> dict:
    options: dict = {
        "outtmpl": str(Path(target_dir) / "%(title).70s-%(id)s.%(ext)s"),
        "noplaylist": True,
        "playlistend": 1,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "ignoreerrors": False,
        "socket_timeout": YTDLP_SOCKET_TIMEOUT,
        "retries": YTDLP_RETRIES,
        "fragment_retries": YTDLP_RETRIES,
        "extractor_retries": 2,
        "concurrent_fragment_downloads": YTDLP_FRAGMENT_CONCURRENCY,
        "buffersize": 512 * 1024,
        "file_access_retries": 2,
        "overwrites": False,
        "restrictfilenames": True,
        "cachedir": False,
        "progress_hooks": [make_progress_hook(mode, cancel_event)],
    }
    if FFMPEG_LOCATION:
        options["ffmpeg_location"] = FFMPEG_LOCATION

    if mode == "audio":
        options.update(
            {
                "format": "bestaudio/best",
                "postprocessors": [
                    {
                        "key": "FFmpegExtractAudio",
                        "preferredcodec": "mp3",
                        "preferredquality": str(AUDIO_BITRATE_KBPS),
                    }
                ],
            }
        )
    else:
        options.update(
            {
                "format": build_video_format(height, first_attempt),
                # Birlashtirish oqimlarni qayta kodlamasdan (copy) bajariladi.
                "merge_output_format": "mp4",
            }
        )
    return options


def clear_directory(target_dir: str) -> None:
    for item in Path(target_dir).iterdir():
        try:
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
        except OSError:
            logger.warning("Vaqtinchalik faylni o'chirib bo'lmadi: %s", item)


def _to_int(value: object) -> int | None:
    try:
        number = int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def single_download_attempt(
    url: str,
    mode: str,
    target_dir: str,
    height: int,
    first_attempt: bool,
    cancel_event: threading.Event,
) -> DownloadResult:
    options = build_ydl_options(
        mode, target_dir, height, first_attempt, cancel_event
    )
    try:
        with YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
    except DownloadError as error:
        inner = error.exc_info[1] if getattr(error, "exc_info", None) else None
        if isinstance(inner, (FileTooLargeError, DownloadCancelledError)):
            raise inner from error
        if TOO_LARGE_MARK in str(error):
            raise FileTooLargeError() from error
        raise

    if not info:
        raise MediaNotFoundError("Media ma'lumoti topilmadi.")

    if info.get("entries"):
        info = next((entry for entry in info["entries"] if entry), None)
        if not info:
            raise MediaNotFoundError("Havolada yuklab olinadigan fayl topilmadi.")

    if mode == "audio":
        # Faqat FFmpeg tayyorlagan MP3 qabul qilinadi.
        valid_extensions = {".mp3"}
    else:
        valid_extensions = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi"}

    files = [
        item
        for item in Path(target_dir).rglob("*")
        if item.is_file()
        and item.suffix.lower() in valid_extensions
        and not item.name.endswith((".part", ".ytdl"))
    ]
    if not files:
        if mode == "audio":
            raise MediaNotFoundError(
                "Audio MP3 formatiga o'tkazilmadi. FFmpeg o'rnatilganini tekshiring."
            )
        raise MediaNotFoundError("Yuklab olingan fayl topilmadi.")

    # MP4 ustuvor, keyin oxirgi yaratilgani.
    media_path = max(
        files,
        key=lambda item: (item.suffix.lower() == ".mp4", item.stat().st_mtime),
    )
    file_size = media_path.stat().st_size
    if file_size > MAX_FILE_SIZE:
        raise FileTooLargeError()

    return DownloadResult(
        path=str(media_path),
        size=file_size,
        title=one_line(info.get("title"), 64),
        duration=_to_int(info.get("duration")),
        width=_to_int(info.get("width")),
        height=_to_int(info.get("height")),
    )


def download_media_sync(
    url: str,
    mode: str,
    target_dir: str,
    cancel_event: threading.Event,
) -> DownloadResult:
    """yt-dlp orqali media yuklaydi. Bu funksiya alohida thread'da ishlaydi."""
    if mode == "audio":
        return single_download_attempt(
            url, mode, target_dir, VIDEO_HEIGHTS[0], True, cancel_event
        )

    # Video 720p dan boshlanadi. 50 MB dan oshsa, pastroq sifat sinab ko'riladi.
    for index, height in enumerate(VIDEO_HEIGHTS):
        try:
            return single_download_attempt(
                url, mode, target_dir, height, index == 0, cancel_event
            )
        except FileTooLargeError:
            logger.info(
                "%dp variant 50 MB dan oshdi, pastroq sifat sinab ko'riladi",
                height,
            )
            clear_directory(target_dir)
    raise FileTooLargeError()


def friendly_download_error(error: Exception) -> str:
    text = str(error).lower()

    if TOO_LARGE_MARK in text or "max-filesize" in text or "larger than" in text:
        return "❌ Fayl hajmi 50 MB dan oshdi.\n\nIltimos, kichikroq media tanlang."
    if "private" in text or "login" in text or "sign in" in text:
        return (
            "🔒 Bu media yopiq yoki tizimga kirishni talab qiladi. "
            "Ochiq havolani yuboring."
        )
    if "unsupported url" in text:
        return "Bu havola turi qo'llab-quvvatlanmaydi. Boshqa havola yuboring."
    if "ffmpeg" in text or "ffprobe" in text:
        return "FFmpeg bilan bog'liq muammo yuz berdi. Server sozlamasini tekshirish kerak."
    if "not available" in text or "404" in text or "unavailable" in text:
        return "Bu video yoki audio mavjud emas, o'chirilgan yoki ochiq emas."
    if "timed out" in text or "timeout" in text or "connection" in text:
        return "🌐 Internet aloqasida muammo bo'ldi. Birozdan keyin qayta urinib ko'ring."
    return (
        "Havoladan media yuklab olinmadi. Havola ochiqligini tekshirib, "
        "qayta urinib ko'ring."
    )


# -----------------------------------------------------------------------------
# Bot va dispatcher
# -----------------------------------------------------------------------------


if not BOT_TOKEN:
    raise SystemExit(
        "BOT_TOKEN topilmadi. .env fayliga BOT_TOKEN qiymatini kiriting."
    )

try:
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(link_preview_is_disabled=True),
    )
except TokenValidationError:
    raise SystemExit(
        "BOT_TOKEN formati noto'g'ri. .env faylidagi qiymatni tekshiring."
    )

dp = Dispatcher(storage=MemoryStorage())
router = Router()
db = Database(DB_PATH)


async def safe_answer(
    message: Message,
    text: str,
    markup: InlineKeyboardMarkup | ReplyKeyboardRemove | None = None,
) -> Message | None:
    try:
        return await message.answer(text, reply_markup=markup)
    except TelegramRetryAfter as error:
        await asyncio.sleep(min(float(error.retry_after), 10))
        try:
            return await message.answer(text, reply_markup=markup)
        except TelegramAPIError:
            logger.warning("Xabarni qayta yuborib bo'lmadi")
    except TelegramAPIError as error:
        logger.warning("Xabar yuborilmadi: %s", error)
    return None


async def edit_admin_message(
    message: Message,
    text: str,
    markup: InlineKeyboardMarkup | None = None,
) -> None:
    try:
        await message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as error:
        if "message is not modified" not in str(error).lower():
            await safe_answer(message, text, markup)
    except TelegramAPIError as error:
        logger.warning("Admin xabarini tahrirlab bo'lmadi: %s", error)


# -----------------------------------------------------------------------------
# Majburiy obuna
# -----------------------------------------------------------------------------


class SubscriptionCheckError(Exception):
    """Majburiy kanal a'zoligini ishonchli tekshirib bo'lmaganda ko'tariladi."""


async def user_is_member(chat_id: int, user_id: int) -> bool:
    """Telegram getChatMember orqali haqiqiy a'zolikni tekshiradi.

    Tekshiruv API xatosi bilan bajarilmasa, xato qaytariladi va foydalanuvchiga
    asossiz ruxsat berilmaydi. Bot majburiy kanalda administrator bo'lishi kerak.
    """
    try:
        member = await bot.get_chat_member(chat_id=chat_id, user_id=user_id)
    except TelegramBadRequest as error:
        text = str(error).lower()
        if "user not found" in text or "participant_id_invalid" in text:
            return False
        logger.warning("Majburiy kanal %s tekshirilmadi: %s", chat_id, error)
        raise SubscriptionCheckError(
            f"{chat_id} kanalini tekshirib bo'lmadi. Bot adminligini va ID ni tekshiring."
        ) from error
    except (TelegramRetryAfter, TelegramForbiddenError, TelegramAPIError) as error:
        logger.warning("Majburiy kanal %s tekshiruvida Telegram xatosi: %s", chat_id, error)
        raise SubscriptionCheckError(
            f"{chat_id} kanalini tekshirib bo'lmadi. Bot adminligini va internetni tekshiring."
        ) from error

    status = member.status
    if status in {
        ChatMemberStatus.CREATOR,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.MEMBER,
    }:
        return True
    if status == ChatMemberStatus.RESTRICTED:
        return bool(getattr(member, "is_member", False))
    return False


async def missing_subscriptions(user_id: int) -> list:
    channels = await db.required_channels()
    if not channels:
        return []
    results = await asyncio.gather(
        *(user_is_member(int(row["chat_id"]), user_id) for row in channels)
    )
    return [row for row, joined in zip(channels, results) if not joined]


def subscription_text(channels: list) -> str:
    lines = [
        "🔐 TEZ YUKLA | OBUNA TALABI",
        "",
        "❌ Hurmatli foydalanuvchi!",
        "",
        "TEZ YUKLA xizmatlaridan foydalanish uchun quyidagi hamkor kanallarimizga obuna bo'ling:",
        "",
        "📢 HAMKOR KANALLAR:",
    ]
    for index, row in enumerate(channels, start=1):
        lines.append(f"{index}. {one_line(row['title'], 60)}")
    lines.extend(
        [
            "",
            "Obuna bo'lgach, pastdagi tasdiqlash tugmasini bosing.",
            "✅ Obunangiz tekshirilgach, TEZ YUKLA xizmatlari ochiladi.",
        ]
    )
    return "\n".join(lines)


async def ensure_subscribed(message: Message) -> bool:
    """Obunani tekshiradi; API xatosida ham kirishga ruxsat bermaydi."""
    if not message.from_user:
        return False
    try:
        missing = await missing_subscriptions(message.from_user.id)
    except SubscriptionCheckError:
        await safe_answer(
            message,
            "⚠️ Majburiy obunani tekshirib bo'lmadi. Bot barcha majburiy "
            "kanallarda administrator ekanini va kanal ID raqamlarini tekshiring.",
        )
        return False
    if not missing:
        return True
    await safe_answer(
        message,
        subscription_text(missing),
        subscription_keyboard(missing, message.from_user.id),
    )
    return False


# -----------------------------------------------------------------------------
# Admin bo'limlarini yig'ish
# -----------------------------------------------------------------------------

HOME_TEXT = "🛠 TEZ YUKLA — boshqaruv paneli\n\nKerakli bo'limni tanlang:"


def format_required_list(rows: list) -> str:
    lines = [
        "⚙️ MAJBURIY OBUNA SOZLAMALARI",
        "",
        "Holat: "
        + (f"faol ({len(rows)} ta kanal)" if rows else "o'chiq (kanal yo'q)"),
        "",
    ]
    if not rows:
        lines.append("Majburiy kanal belgilanmagan. Bot odatdagidek ishlaydi.")
    for index, row in enumerate(rows, start=1):
        lines.append(
            f"{index}. {one_line(row['title'], 55)}\n"
            f"   ID: {row['chat_id']}\n"
            f"   Havola: {row['link']}"
        )
    lines.extend(
        [
            "",
            "ℹ️ Bot har bir majburiy kanalda administrator bo'lishi kerak.",
        ]
    )
    return "\n".join(lines)[:3900]


async def build_section(section: str) -> tuple[str, InlineKeyboardMarkup]:
    if section == "stats":
        stats = await db.statistics()
        videos = stats.get("videos", 0)
        audios = stats.get("audios", 0)
        videos_ok = stats.get("videos_ok", 0)
        audios_ok = stats.get("audios_ok", 0)
        text = (
            "📊 BOT STATISTIKASI\n\n"
            f"👥 Jami foydalanuvchilar: {stats.get('users', 0)}\n"
            f"👥 Jami guruhlar: {stats.get('groups_count', 0)}\n"
            f"📢 Kanallar: {stats.get('channels_count', 0)}\n"
            f"⚙️ Majburiy kanallar: {stats.get('required_count', 0)}\n\n"
            f"🎬 Yuklangan videolar: {videos_ok}\n"
            f"🎵 Yuklangan audiolar: {audios_ok}\n"
            f"✅ Muvaffaqiyatli yuklashlar: {videos_ok + audios_ok}\n"
            f"❌ Xatolik bilan tugagan yuklashlar: "
            f"{(videos - videos_ok) + (audios - audios_ok)}\n\n"
            f"📣 Reklamalar soni: {stats.get('ads', 0)}\n"
            f"✅ Yetkazilgan reklama xabarlari: {stats.get('ad_sent', 0)}\n"
            f"⚠️ Reklama xatolari: {stats.get('ad_failed', 0)}"
        )
        return text, nav_keyboard("admin:home")

    if section == "users":
        rows = await db.recent_users(20)
        lines = ["👥 OXIRGI 20 TA FOYDALANUVCHI", ""]
        if not rows:
            lines.append("Hozircha foydalanuvchilar yo'q.")
        for index, row in enumerate(rows, start=1):
            name = one_line(row["first_name"], 35)
            username = (
                "@" + one_line(row["username"], 32)
                if row["username"]
                else "username yo'q"
            )
            joined = str(row["joined_at"] or "")[:16].replace("T", " ")
            lines.append(
                f"{index}. {name} | {username}\n"
                f"   ID: {row['telegram_id']}\n"
                f"   Sana: {joined or '-'}"
            )
        return "\n".join(lines)[:3900], nav_keyboard("admin:home")

    if section == "groups":
        rows = await db.recent_groups(30)
        lines = ["👥 GURUHLAR RO'YXATI", ""]
        if not rows:
            lines.append(
                "Hozircha guruh yo'q. Bot guruhga qo'shilganda "
                "yoki undan chiqarilganda bu yerda ko'rinadi."
            )
        for index, row in enumerate(rows, start=1):
            lines.append(
                f"{index}. {one_line(row['title'], 55)}\n"
                f"   ID: {row['chat_id']}\n"
                f"   Bot holati: {display_group_status(row['bot_status'])}"
            )
        return "\n".join(lines)[:3900], nav_keyboard("admin:home")

    if section == "channels":
        return (
            "📢 KANALLAR BOSHQARUVI\n\nKerakli amalni tanlang:",
            channels_keyboard(),
        )

    if section == "channels_list":
        rows = await db.all_channels(50)
        lines = ["📢 KANALLAR RO'YXATI", ""]
        if not rows:
            lines.append("Hozircha kanal kiritilmagan.")
        for index, row in enumerate(rows, start=1):
            lines.append(
                f"{index}. {one_line(row['title'], 55)}\n"
                f"   ID: {row['chat_id']}\n"
                f"   Boshlang'ich obunachi: {row['initial_subscribers']}\n"
                f"   Maqsad: {row['goal']}"
            )
        return "\n".join(lines)[:3900], nav_keyboard("admin:channels")

    if section == "req":
        rows = await db.required_channels()
        return format_required_list(rows), required_keyboard()

    return HOME_TEXT, admin_keyboard()


async def flow_intro(flow: str) -> str:
    """O'chirish oqimlarida joriy ro'yxatni qo'shimcha ko'rsatadi."""
    if flow == "channel_del":
        rows = await db.all_channels(50)
        if not rows:
            return "\n\nRo'yxat bo'sh."
        lines = ["", "", "Mavjud kanallar:"]
        for index, row in enumerate(rows, start=1):
            lines.append(f"{index}. {one_line(row['title'], 45)} ({row['chat_id']})")
        return "\n".join(lines)
    if flow == "req_del":
        rows = await db.required_channels()
        if not rows:
            return "\n\nMajburiy kanallar ro'yxati bo'sh."
        lines = ["", "", "Mavjud kanallar:"]
        for index, row in enumerate(rows, start=1):
            lines.append(f"{index}. {one_line(row['title'], 45)} ({row['chat_id']})")
        return "\n".join(lines)
    return ""


async def begin_flow(
    flow: str,
    state: FSMContext,
    message: Message,
    edit: bool,
) -> None:
    config = FLOWS[flow]
    await state.clear()
    await state.set_state(config["states"][0])
    text = (config["prompts"][0] + await flow_intro(flow))[:3900]
    markup = nav_keyboard("admin:back")
    if edit:
        await edit_admin_message(message, text, markup)
    else:
        await safe_answer(message, text, markup)


async def reject_non_admin(message: Message, state: FSMContext | None = None) -> bool:
    """Admin bo'lmasa True qaytaradi (va rad xabarini yuboradi)."""
    if message.from_user and is_admin(message.from_user.id):
        return False
    if state is not None:
        await state.clear()
    await safe_answer(message, "⛔ Ruxsat yo'q!")
    return True


def clean_text(message: Message) -> str | None:
    """Matnni qaytaradi; buyruq yoki matn bo'lmasa None."""
    text = (message.text or "").strip()
    if not text or text.startswith("/"):
        return None
    return text


def resolve_target(text: str, rows: list) -> int | None:
    """ID yoki ro'yxatdagi tartib raqamini kanal ID'siga aylantiradi."""
    try:
        value = int(text)
    except ValueError:
        return None
    if 1 <= value <= len(rows):
        return int(rows[value - 1]["chat_id"])
    return value


# -----------------------------------------------------------------------------
# Foydalanuvchi buyruqlari
# -----------------------------------------------------------------------------

def welcome_text(first_name: str | None = None) -> str:
    name = one_line(first_name, 40) if first_name else "foydalanuvchi"
    return (
        f"Assalomu alaykum, {name}! 👋\n\n"
        "📥 TEZ YUKLA botiga xush kelibsiz!\n\n"
        "Video va audio yuklash endi yanada oson.\n\n"
        "🌐 Instagram, YouTube va boshqa qo'llab-quvvatlanadigan platformalardan "
        "media havolasini yuboring.\n\n"
        "⚡ Tezkor yuklash.\n"
        "🎬 Yuqori sifatli video.\n"
        "🎵 MP3 audio.\n\n"
        "📦 Maksimal fayl hajmi: 50 MB.\n\n"
        "🚀 Havolani yuboring va TEZ YUKLA xizmatidan foydalaning!"
    )


@router.message(CommandStart())
async def start_handler(message: Message, state: FSMContext) -> None:
    await state.clear()
    if message.from_user and message.chat.type == "private":
        await db.register_user(message.from_user)
        USER_MODES.pop(message.from_user.id, None)

    if not await ensure_subscribed(message):
        return
    await safe_answer(
        message,
        welcome_text(message.from_user.first_name if message.from_user else None),
        ReplyKeyboardRemove(),
    )


@router.message(Command("checksub"))
async def checksub_handler(message: Message) -> None:
    if not message.from_user:
        return
    try:
        missing = await missing_subscriptions(message.from_user.id)
    except SubscriptionCheckError:
        await safe_answer(
            message,
            "⚠️ Majburiy obunani tekshirib bo'lmadi. Bot barcha majburiy "
            "kanallarda administrator ekanini va kanal ID raqamlarini tekshiring.",
        )
        return
    if missing:
        await safe_answer(
            message,
            subscription_text(missing),
            subscription_keyboard(missing, message.from_user.id),
        )
        return
    await safe_answer(
        message,
        "✅ Obuna tasdiqlandi!\n\n"
        + welcome_text(message.from_user.first_name),
        ReplyKeyboardRemove(),
    )


@router.message(Command("help"))
async def help_handler(message: Message) -> None:
    await safe_answer(
        message,
        "📌 TEZ YUKLA — foydalanish\n\n"
        "🎬 Video: ochiq havolani yuboring yoki /video HAVOLA\n"
        "🎵 Audio (MP3): /audio yuboring va keyingi havolani yuboring, "
        "yoki /audio HAVOLA\n"
        "📢 Obunani tekshirish: /checksub\n"
        "❌ Bekor qilish: /cancel\n\n"
        "Maksimal fayl hajmi: 50 MB.\n"
        "Yopiq yoki login talab qiladigan materiallar yuklanmaydi.",
    )


@router.message(Command("cancel"))
async def cancel_handler(message: Message, state: FSMContext) -> None:
    await state.clear()
    if message.from_user:
        USER_MODES.pop(message.from_user.id, None)
    await safe_answer(message, "Amal bekor qilindi.")


async def mode_command(
    message: Message,
    command: CommandObject,
    mode: str,
) -> None:
    if not message.from_user:
        return
    if message.chat.type == "private":
        await db.register_user(message.from_user)
    if not await ensure_subscribed(message):
        return

    args = (command.args or "").strip()
    if args:
        await accept_and_download(message, args, mode)
        return

    USER_MODES[message.from_user.id] = mode
    if mode == "audio":
        await safe_answer(
            message,
            "🎵 Keyingi havolangiz MP3 formatida yuklanadi. Havolani yuboring.",
        )
    else:
        await safe_answer(message, "🎬 Video havolasini yuboring.")


@router.message(Command("audio"))
async def audio_command(message: Message, command: CommandObject) -> None:
    await mode_command(message, command, "audio")


@router.message(Command("video"))
async def video_command(message: Message, command: CommandObject) -> None:
    await mode_command(message, command, "video")


@router.callback_query(F.data.startswith("subscription:check:"))
async def subscription_check_callback(callback: CallbackQuery) -> None:
    """Faqat obuna oynasini olgan foydalanuvchining tasdiqlashini qabul qiladi."""
    if not callback.from_user or not callback.message or not isinstance(callback.message, Message):
        await callback.answer("Xabarni aniqlab bo'lmadi.", show_alert=True)
        return

    try:
        owner_id = int((callback.data or "").rsplit(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer("Tasdiqlash havolasi noto'g'ri.", show_alert=True)
        return

    if callback.from_user.id != owner_id:
        await callback.answer("Bu obuna oynasi boshqa foydalanuvchi uchun.", show_alert=True)
        return

    try:
        missing = await missing_subscriptions(owner_id)
    except SubscriptionCheckError:
        await callback.answer(
            "Obunani tekshirib bo'lmadi. Bot adminligi va kanal ID sini tekshiring.",
            show_alert=True,
        )
        return

    if missing:
        try:
            await callback.message.edit_text(
                subscription_text(missing),
                reply_markup=subscription_keyboard(missing, owner_id),
            )
        except TelegramBadRequest as error:
            if "message is not modified" not in str(error).lower():
                logger.warning("Obuna oynasini yangilab bo'lmadi: %s", error)
        await callback.answer("Hali barcha kanallarga obuna bo'lmagansiz.", show_alert=True)
        return

    await callback.answer("✅ Obuna tasdiqlandi!")
    try:
        await callback.message.edit_text(
            welcome_text(callback.from_user.first_name),
            reply_markup=None,
        )
    except TelegramAPIError as error:
        logger.warning("Obuna tasdiqlangandan keyin xabarni yangilab bo'lmadi: %s", error)
        await safe_answer(callback.message, welcome_text(callback.from_user.first_name))


# -----------------------------------------------------------------------------
# Admin buyruqlari
# -----------------------------------------------------------------------------


@router.message(Command("admin"))
async def admin_command(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message):
        return
    await state.clear()
    await safe_answer(message, HOME_TEXT, admin_keyboard())


@router.message(Command("required_channels"))
async def required_channels_command(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message):
        return
    await state.clear()
    text, markup = await build_section("req")
    await safe_answer(message, text, markup)


@router.message(Command("add_required_channel"))
async def add_required_channel_command(
    message: Message,
    state: FSMContext,
) -> None:
    if await reject_non_admin(message):
        return
    await begin_flow("req_add", state, message, edit=False)


@router.message(Command("remove_required_channel"))
async def remove_required_channel_command(
    message: Message,
    state: FSMContext,
) -> None:
    if await reject_non_admin(message):
        return
    await begin_flow("req_del", state, message, edit=False)


# -----------------------------------------------------------------------------
# Admin panel callback'lari
# -----------------------------------------------------------------------------

SECTION_ACTIONS = {
    "home",
    "stats",
    "users",
    "groups",
    "channels",
    "channels_list",
    "req",
}
FLOW_ACTIONS = {
    "add_channel": "channel",
    "del_channel": "channel_del",
    "broadcast": "broadcast",
    "req_add": "req_add",
    "req_del": "req_del",
}


@router.callback_query(F.data.startswith("admin:"))
async def admin_callback_handler(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    # Har bir admin callback'ida Telegram ID qayta tekshiriladi.
    if not callback.from_user or not is_admin(callback.from_user.id):
        await callback.answer("⛔ Ruxsat yo'q!", show_alert=True)
        return

    await callback.answer()
    message = callback.message
    if not isinstance(message, Message):
        return

    action = (callback.data or "").split(":", 1)[1]

    if action in SECTION_ACTIONS:
        await state.clear()
        text, markup = await build_section(action)
        await edit_admin_message(message, text, markup)
        return

    if action in FLOW_ACTIONS:
        await begin_flow(FLOW_ACTIONS[action], state, message, edit=True)
        return

    if action == "back":
        flow, index = locate_flow(await state.get_state())
        if flow is None:
            await state.clear()
            text, markup = await build_section("home")
            await edit_admin_message(message, text, markup)
            return
        config = FLOWS[flow]
        if index == 0:
            await state.clear()
            text, markup = await build_section(config["parent"])
            await edit_admin_message(message, text, markup)
            return
        await state.set_state(config["states"][index - 1])
        await edit_admin_message(
            message,
            config["prompts"][index - 1],
            nav_keyboard("admin:back"),
        )
        return

    await state.clear()
    text, markup = await build_section("home")
    await edit_admin_message(message, text, markup)


# -----------------------------------------------------------------------------
# Admin FSM: kanal qo'shish/o'chirish
# -----------------------------------------------------------------------------


@router.message(AddChannelStates.waiting_title)
async def add_channel_title_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return
    text = clean_text(message)
    if not text:
        await safe_answer(message, "Kanal nomini matn ko'rinishida yuboring.")
        return

    await state.update_data(channel_title=one_line(text, 100))
    await state.set_state(AddChannelStates.waiting_chat_id)
    await safe_answer(
        message, FLOWS["channel"]["prompts"][1], nav_keyboard("admin:back")
    )


@router.message(AddChannelStates.waiting_chat_id)
async def add_channel_id_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return
    try:
        chat_id = int((clean_text(message) or "").strip())
        if chat_id >= 0:
            raise ValueError
    except ValueError:
        await safe_answer(
            message, "Kanal ID raqami noto'g'ri. Masalan: -1001234567890"
        )
        return

    await state.update_data(channel_chat_id=chat_id)
    await state.set_state(AddChannelStates.waiting_initial_subscribers)
    await safe_answer(
        message, FLOWS["channel"]["prompts"][2], nav_keyboard("admin:back")
    )


@router.message(AddChannelStates.waiting_initial_subscribers)
async def add_channel_subscribers_handler(
    message: Message,
    state: FSMContext,
) -> None:
    if await reject_non_admin(message, state):
        return
    try:
        initial_subscribers = int((clean_text(message) or "").strip())
        if initial_subscribers < 0:
            raise ValueError
    except ValueError:
        await safe_answer(
            message, "Obunachilar sonini 0 yoki undan katta raqamda kiriting."
        )
        return

    await state.update_data(channel_initial_subscribers=initial_subscribers)
    await state.set_state(AddChannelStates.waiting_goal)
    await safe_answer(
        message, FLOWS["channel"]["prompts"][3], nav_keyboard("admin:back")
    )


@router.message(AddChannelStates.waiting_goal)
async def add_channel_goal_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return
    try:
        goal = int((clean_text(message) or "").strip())
        if goal < 0:
            raise ValueError
    except ValueError:
        await safe_answer(message, "Maqsadni 0 yoki undan katta raqamda kiriting.")
        return

    data = await state.get_data()
    try:
        title = str(data.get("channel_title", "Nomsiz kanal"))
        chat_id = int(data["channel_chat_id"])
        initial_subscribers = int(data["channel_initial_subscribers"])
    except (KeyError, TypeError, ValueError):
        await state.clear()
        await safe_answer(
            message,
            "Ma'lumotlar yo'qolgan. Iltimos, kanalni qaytadan qo'shing.",
            channels_keyboard(),
        )
        return

    await db.add_channel(chat_id, title, initial_subscribers, goal)
    await state.clear()
    await safe_answer(
        message,
        "✅ Kanal muvaffaqiyatli saqlandi!\n\n"
        f"📢 Nomi: {title}\n"
        f"🆔 ID: {chat_id}\n"
        f"👥 Boshlang'ich obunachi: {initial_subscribers}\n"
        f"🎯 Maqsad: {goal}",
        channels_keyboard(),
    )


@router.message(DeleteChannelStates.waiting_target)
async def delete_channel_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return
    rows = await db.all_channels(50)
    chat_id = resolve_target((clean_text(message) or "").strip(), rows)
    if chat_id is None:
        await safe_answer(
            message, "Noto'g'ri qiymat. Kanal ID yoki tartib raqamini yuboring."
        )
        return

    removed = await db.remove_channel(chat_id)
    await state.clear()
    if removed:
        await safe_answer(
            message, f"✅ Kanal o'chirildi.\n🆔 ID: {chat_id}", channels_keyboard()
        )
    else:
        await safe_answer(
            message, "⚠️ Bunday kanal ro'yxatda topilmadi.", channels_keyboard()
        )


# -----------------------------------------------------------------------------
# Admin FSM: majburiy kanallar
# -----------------------------------------------------------------------------


@router.message(AddRequiredStates.waiting_title)
async def add_required_title_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return
    text = clean_text(message)
    if not text:
        await safe_answer(message, "Kanal nomini matn ko'rinishida yuboring.")
        return

    await state.update_data(req_title=one_line(text, 100))
    await state.set_state(AddRequiredStates.waiting_chat_id)
    await safe_answer(
        message, FLOWS["req_add"]["prompts"][1], nav_keyboard("admin:back")
    )


@router.message(AddRequiredStates.waiting_chat_id)
async def add_required_id_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return
    try:
        chat_id = int((clean_text(message) or "").strip())
        if chat_id >= 0:
            raise ValueError
    except ValueError:
        await safe_answer(
            message, "Kanal ID raqami noto'g'ri. Masalan: -1001234567890"
        )
        return

    await state.update_data(req_chat_id=chat_id)
    await state.set_state(AddRequiredStates.waiting_link)
    await safe_answer(
        message, FLOWS["req_add"]["prompts"][2], nav_keyboard("admin:back")
    )


@router.message(AddRequiredStates.waiting_link)
async def add_required_link_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return
    link = (clean_text(message) or "").strip()
    if link.startswith("@") and re.fullmatch(r"@[A-Za-z0-9_]{4,}", link):
        link = "https://t.me/" + link[1:]
    if not CHANNEL_LINK_RE.match(link):
        await safe_answer(
            message,
            "Havola noto'g'ri. Masalan: https://t.me/kanal_nomi "
            "yoki https://t.me/+AbCdEf",
        )
        return

    data = await state.get_data()
    try:
        title = str(data.get("req_title", "Nomsiz kanal"))
        chat_id = int(data["req_chat_id"])
    except (KeyError, TypeError, ValueError):
        await state.clear()
        await safe_answer(
            message,
            "Ma'lumotlar yo'qolgan. Iltimos, kanalni qaytadan qo'shing.",
            required_keyboard(),
        )
        return

    await db.add_required_channel(chat_id, title, link)
    await state.clear()

    warning = ""
    try:
        me = await bot.me()
        bot_member = await bot.get_chat_member(chat_id=chat_id, user_id=me.id)
        if bot_member.status not in {
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.CREATOR,
        }:
            warning = (
                "\n\n⚠️ Bot bu kanalda administrator emas. Obunani tekshirish "
                "uchun botni kanalga administrator qiling."
            )
    except TelegramAPIError as error:
        logger.warning("Majburiy kanalda bot holati tekshirilmadi: %s", error)
        warning = (
            "\n\n⚠️ Bot bu kanalni ko'ra olmadi. Kanal ID to'g'riligini va "
            "bot kanalda administrator ekanini tekshiring."
        )

    await safe_answer(
        message,
        "✅ Majburiy kanal saqlandi!\n\n"
        f"📢 Nomi: {title}\n"
        f"🆔 ID: {chat_id}\n"
        f"🔗 Havola: {link}" + warning,
        required_keyboard(),
    )


@router.message(RemoveRequiredStates.waiting_target)
async def remove_required_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return
    rows = await db.required_channels()
    chat_id = resolve_target((clean_text(message) or "").strip(), rows)
    if chat_id is None:
        await safe_answer(
            message, "Noto'g'ri qiymat. Kanal ID yoki tartib raqamini yuboring."
        )
        return

    removed = await db.remove_required_channel(chat_id)
    await state.clear()
    if removed:
        await safe_answer(
            message,
            f"✅ Majburiy kanal o'chirildi.\n🆔 ID: {chat_id}",
            required_keyboard(),
        )
    else:
        await safe_answer(
            message, "⚠️ Bunday kanal ro'yxatda topilmadi.", required_keyboard()
        )


# -----------------------------------------------------------------------------
# Admin FSM: reklama tarqatish
# -----------------------------------------------------------------------------


@router.message(BroadcastStates.waiting_text)
async def broadcast_text_handler(message: Message, state: FSMContext) -> None:
    if await reject_non_admin(message, state):
        return

    text = (message.text or "").strip()
    if not text:
        await safe_answer(message, "Reklama matni bo'sh bo'lmasin.")
        return
    if len(text) > 4096:
        await safe_answer(
            message, "Matn 4096 belgidan oshmasligi kerak. Qisqartirib yuboring."
        )
        return

    await state.clear()
    users = await db.all_user_ids()
    sent_count = 0
    failed_count = 0
    progress = await safe_answer(
        message, f"📣 Tarqatish boshlandi. Qabul qiluvchilar: {len(users)}"
    )

    for row in users:
        user_id = int(row["telegram_id"])
        try:
            await bot.send_message(user_id, text)
            sent_count += 1
        except TelegramRetryAfter as error:
            await asyncio.sleep(float(error.retry_after) + 0.5)
            try:
                await bot.send_message(user_id, text)
                sent_count += 1
            except TelegramAPIError:
                failed_count += 1
                logger.warning("Reklama qayta yuborilmadi: %s", user_id)
        except (TelegramForbiddenError, TelegramBadRequest):
            failed_count += 1
        except TelegramAPIError:
            failed_count += 1
        except Exception:
            failed_count += 1
            logger.exception("Reklama yuborishda kutilmagan xato: %s", user_id)

        # Telegram flood limitidan (taxminan 30 xabar/soniya) ancha past tezlik.
        await asyncio.sleep(0.05)

    await db.add_ad_history(message.from_user.id, text, sent_count, failed_count)

    result = (
        "✅ REKLAMA TARQATISH YAKUNLANDI\n\n"
        f"👥 Jami: {len(users)}\n"
        f"✅ Muvaffaqiyatli: {sent_count}\n"
        f"⚠️ Xato: {failed_count}"
    )
    markup = nav_keyboard("admin:home")
    try:
        if progress is not None:
            await progress.edit_text(result, reply_markup=markup)
        else:
            await safe_answer(message, result, markup)
    except TelegramAPIError:
        await safe_answer(message, result, markup)


# -----------------------------------------------------------------------------
# Guruh holatini kuzatish
# -----------------------------------------------------------------------------


@router.my_chat_member()
async def my_chat_member_handler(update: ChatMemberUpdated) -> None:
    if update.chat.type not in {"group", "supergroup"}:
        return
    try:
        await db.update_group(update)
        logger.info(
            "Guruh holati yangilandi: %s (%s)",
            update.chat.id,
            update.chat.title,
        )
    except Exception:
        logger.exception("Guruh holatini bazaga yozishda xato")


# -----------------------------------------------------------------------------
# Havolani yuklab, foydalanuvchiga yuborish
# -----------------------------------------------------------------------------


async def accept_and_download(message: Message, text: str, mode: str) -> None:
    """Matndan havolani ajratadi, tekshiradi va yuklashni boshlaydi."""
    match = URL_FIND_RE.search(text or "")
    if not match:
        await safe_answer(
            message,
            "⚠️ Havola topilmadi. https:// bilan boshlanadigan havolani yuboring.",
        )
        return

    valid, result = validate_media_url(match.group(0))
    if not valid:
        await safe_answer(message, "⚠️ " + result)
        return

    await run_download(message, result, mode)


def cache_video(owner_id: int, url: str, result: DownloadResult) -> str:
    token = uuid.uuid4().hex[:16]
    directory = str(Path(result.path).parent)
    MEDIA_CACHE[token] = CachedVideo(
        token=token,
        owner_id=owner_id,
        url=url,
        path=result.path,
        directory=directory,
        title=result.title,
        size=result.size,
        expires_at=time.time() + MEDIA_CACHE_TTL_SECONDS,
    )
    return token


async def send_media(
    message: Message,
    result: DownloadResult,
    mode: str,
    source_url: str,
) -> bool:
    """Media yuboradi. Video uchun vaqtinchalik cache va inline tugmalar yaratadi.

    True qaytarsa, video papkasi callback tugmalari uchun saqlab qolinadi.
    Audio uchun False qaytariladi va vaqtinchalik fayl keyin tozalanadi.
    """
    chat_id = message.chat.id

    if mode == "audio":
        await bot.send_audio(
            chat_id=chat_id,
            audio=FSInputFile(result.path, chunk_size=UPLOAD_CHUNK_SIZE),
            caption=MEDIA_CAPTION,
            title=result.title,
            duration=result.duration,
            request_timeout=UPLOAD_TIMEOUT,
        )
        return False

    if not message.from_user:
        raise RuntimeError("Video egasini aniqlab bo'lmadi.")

    media_token = cache_video(message.from_user.id, source_url, result)
    markup = video_keyboard(media_token)
    try:
        if Path(result.path).suffix.lower() == ".mp4":
            try:
                await bot.send_video(
                    chat_id=chat_id,
                    video=FSInputFile(result.path, chunk_size=UPLOAD_CHUNK_SIZE),
                    caption=MEDIA_CAPTION,
                    supports_streaming=True,
                    duration=result.duration,
                    width=result.width,
                    height=result.height,
                    reply_markup=markup,
                    request_timeout=UPLOAD_TIMEOUT,
                )
                return True
            except TelegramBadRequest as error:
                logger.warning("Video sifatida yuborilmadi, hujjat sifatida: %s", error)

        await bot.send_document(
            chat_id=chat_id,
            document=FSInputFile(result.path, chunk_size=UPLOAD_CHUNK_SIZE),
            caption=MEDIA_CAPTION,
            reply_markup=markup,
            request_timeout=UPLOAD_TIMEOUT,
        )
        return True
    except Exception:
        MEDIA_CACHE.pop(media_token, None)
        raise


def ffmpeg_executable() -> str:
    """FFmpeg executable yo'lini Windows va boshqa tizimlar uchun aniqlaydi."""
    if FFMPEG_LOCATION:
        configured = Path(FFMPEG_LOCATION)
        if configured.is_dir():
            for name in ("ffmpeg.exe", "ffmpeg"):
                candidate = configured / name
                if candidate.is_file():
                    return str(candidate)
        elif configured.is_file():
            return str(configured)
    found = shutil.which("ffmpeg")
    if found:
        return found
    return "ffmpeg.exe" if os.name == "nt" else "ffmpeg"


def extract_audio_sync(source_path: str, output_dir: str) -> str:
    """Aniq shu video faylidan MP3 audio ajratadi."""
    source = Path(source_path)
    if not source.is_file():
        raise MediaNotFoundError("Video fayli muddati tugagan yoki topilmadi.")
    output = Path(output_dir) / f"{source.stem[:60]}-{uuid.uuid4().hex[:8]}.mp3"
    command = [
        ffmpeg_executable(),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(source),
        "-vn",
        "-b:a",
        f"{AUDIO_BITRATE_KBPS}k",
        str(output),
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=DOWNLOAD_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise TimeoutError("Audio ajratish vaqti tugadi.") from error
    if completed.returncode != 0 or not output.is_file():
        details = (completed.stderr or "").strip()
        logger.warning("FFmpeg audio ajratish xatosi: %s", details[-800:])
        raise MediaNotFoundError(
            "Bu videodan audio ajratib bo'lmadi. Videoda audio yo'li bo'lmasligi mumkin."
        )
    if output.stat().st_size > MAX_FILE_SIZE:
        output.unlink(missing_ok=True)
        raise FileTooLargeError()
    return str(output)


async def run_download(message: Message, url: str, mode: str) -> None:
    if not message.from_user:
        return
    user_id = message.from_user.id

    # Bir foydalanuvchining parallel so'rovlari boshqalarga xalaqit bermaydi.
    if user_id in ACTIVE_USERS:
        await safe_answer(
            message,
            "⚠️ Avvalgi so'rovingiz hali tugamadi. "
            "U tugagach, yangi havola yuboring.",
        )
        return
    if QUEUE_COUNTER["waiting"] >= MAX_QUEUE_SIZE:
        await safe_answer(
            message,
            "⚠️ Hozir so'rovlar juda ko'p. Birozdan keyin qayta urinib ko'ring.",
        )
        return

    # Rejim bir martalik: faqat keyingi havola uchun amal qiladi.
    USER_MODES.pop(user_id, None)

    ACTIVE_USERS.add(user_id)
    QUEUE_COUNTER["waiting"] += 1
    in_queue = True

    temp_dir: str | None = None
    keep_temp_dir = False
    cancel_event = threading.Event()
    file_size = 0
    success = False
    emoji_message: Message | None = None
    action_sender = (
        ChatActionSender.upload_voice
        if mode == "audio"
        else ChatActionSender.upload_video
    )

    try:
        # Har bir media so'rovida chatga bitta random emoji yuboriladi.
        # Emoji xabari alohida saqlanadi va finally ichida o'chiriladi.
        try:
            emoji_message = await message.answer(random.choice(RANDOM_EMOJIS))
        except TelegramAPIError as error:
            # Emoji yuborish imkonsiz bo'lsa ham asosiy yuklash davom etadi.
            logger.info("Vaqtinchalik emoji yuborilmadi: %s", error)

        # Telegram'ning "yozmoqda/yuklamoqda" indikatori ko'rsatiladi,
        # alohida kutish matni yuborilmaydi.
        async with action_sender(bot=bot, chat_id=message.chat.id):
            try:
                if not ffmpeg_available():
                    raise FFmpegMissingError

                async with DOWNLOAD_SEMAPHORE:
                    QUEUE_COUNTER["waiting"] -= 1
                    in_queue = False
                    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
                    temp_dir = tempfile.mkdtemp(
                        prefix=TEMP_PREFIX, dir=str(DOWNLOAD_DIR)
                    )
                    logger.info("Yuklash boshlandi: user=%s mode=%s", user_id, mode)
                    result = await asyncio.wait_for(
                        asyncio.to_thread(
                            download_media_sync,
                            url,
                            mode,
                            temp_dir,
                            cancel_event,
                        ),
                        timeout=DOWNLOAD_TIMEOUT,
                    )

                file_size = result.size
                logger.info(
                    "Yuklash tugadi: user=%s mode=%s hajm=%s",
                    user_id,
                    mode,
                    format_bytes(file_size),
                )

                # Telegramga yuborishdan oldin hajm yana aniq o'lchanadi.
                actual_size = os.path.getsize(result.path)
                file_size = actual_size
                if actual_size > MAX_FILE_SIZE:
                    raise FileTooLargeError()

                keep_temp_dir = await send_media(message, result, mode, url)
                success = True
                logger.info("Media yuborildi: user=%s mode=%s", user_id, mode)

            except FFmpegMissingError:
                await safe_answer(
                    message,
                    "⚠️ Serverda FFmpeg topilmadi. FFmpeg o'rnatilib, PATH'ga "
                    "qo'shilishi kerak.",
                )
            except FileTooLargeError:
                await safe_answer(
                    message,
                    "❌ Fayl hajmi 50 MB dan oshdi.\n\n"
                    "Iltimos, kichikroq media tanlang.",
                )
            except MediaNotFoundError as error:
                logger.warning("Media topilmadi: %s", error)
                await safe_answer(message, "⚠️ " + one_line(error, 250))
            except DownloadError as error:
                logger.warning("yt-dlp yuklab olish xatosi: %s", error)
                await safe_answer(message, friendly_download_error(error))
            except DownloadCancelledError:
                logger.warning("Yuklash bekor qilindi: user=%s", user_id)
                await safe_answer(
                    message,
                    "⌛ Yuklash juda uzoq davom etdi. Qayta urinib ko'ring.",
                )
            except TimeoutError:
                cancel_event.set()
                logger.warning("Yuklash vaqti tugadi: user=%s", user_id)
                await safe_answer(
                    message,
                    "⌛ Yuklash juda uzoq davom etdi. Birozdan keyin qayta "
                    "urinib ko'ring.",
                )
            except TelegramRetryAfter as error:
                logger.warning("Telegram tezlik cheklovi: %s", error)
                await safe_answer(
                    message,
                    "⚠️ Telegram vaqtinchalik tezlik cheklovi qo'ydi. "
                    "Birozdan keyin qayta urinib ko'ring.",
                )
            except TelegramNetworkError as error:
                logger.warning("Telegram tarmoq xatosi: %s", error)
                await safe_answer(
                    message,
                    "🌐 Internet aloqasida muammo bo'ldi. Qayta urinib ko'ring.",
                )
            except TelegramForbiddenError as error:
                logger.warning("Foydalanuvchiga yuborib bo'lmadi: %s", error)
            except TelegramAPIError as error:
                logger.exception("Media Telegramga yuborilmadi")
                text = str(error).lower()
                if "too big" in text or "too large" in text:
                    await safe_answer(
                        message,
                        "❌ Fayl hajmi 50 MB dan oshdi.\n\n"
                        "Iltimos, kichikroq media tanlang.",
                    )
                else:
                    await safe_answer(
                        message,
                        "⚠️ Fayl tayyorlandi, lekin Telegramga yuborishda xato "
                        "yuz berdi. Qayta urinib ko'ring.",
                    )
            except OSError as error:
                logger.warning("Tarmoq yoki fayl tizimi xatosi: %s", error)
                await safe_answer(
                    message,
                    "🌐 Internet yoki fayl bilan bog'liq muammo yuz berdi. "
                    "Qayta urinib ko'ring.",
                )
            except Exception:
                logger.exception("Media bilan ishlashda kutilmagan xato")
                await safe_answer(
                    message,
                    "⚠️ Kutilmagan xatolik yuz berdi. Keyinroq qayta urinib ko'ring.",
                )
    finally:
        # Emoji media yuborilgandan keyin ham, yuklash xato bilan tugaganda
        # ham o'chiriladi. O'chirishdagi xato asosiy jarayonga ta'sir qilmaydi.
        if emoji_message is not None:
            try:
                await emoji_message.delete()
            except TelegramAPIError as error:
                logger.info("Vaqtinchalik emoji xabarini o'chirib bo'lmadi: %s", error)
            except Exception:
                logger.exception("Vaqtinchalik emoji xabarini o'chirishda xato")

        cancel_event.set()
        if in_queue:
            QUEUE_COUNTER["waiting"] = max(0, QUEUE_COUNTER["waiting"] - 1)
        ACTIVE_USERS.discard(user_id)

        try:
            await db.add_download_stat(mode, user_id, url, success, file_size)
        except Exception:
            logger.exception("Yuklab olish statistikasini yozib bo'lmadi")

        if temp_dir and not keep_temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


@router.message(F.text)
async def media_link_handler(message: Message) -> None:
    if not message.from_user:
        return

    text = (message.text or "").strip()
    is_private = message.chat.type == "private"

    if not URL_FIND_RE.search(text):
        # Guruhlarda oddiy suhbatga javob berilmaydi.
        if is_private:
            await safe_answer(
                message,
                "Video yoki audio havolasini yuboring.\n\nYordam: /help",
            )
        return

    if is_private:
        await db.register_user(message.from_user)

    # Har bir yuklash so'rovida obuna holati tekshiriladi.
    if not await ensure_subscribed(message):
        return

    mode = USER_MODES.get(message.from_user.id, "video")
    await accept_and_download(message, text, mode)


@router.callback_query(F.data.startswith("media:"))
async def media_callback_handler(callback: CallbackQuery) -> None:
    """Video ostidagi Saqlash va Audio tugmalarini xavfsiz bajaradi."""
    if not callback.from_user or not callback.message or not isinstance(callback.message, Message):
        await callback.answer("Xabarni aniqlab bo'lmadi.", show_alert=True)
        return

    parts = (callback.data or "").split(":", 2)
    if len(parts) != 3:
        await callback.answer("Tugma ma'lumoti noto'g'ri.", show_alert=True)
        return
    action, token = parts[1], parts[2]
    cached = MEDIA_CACHE.get(token)
    if not cached or cached.expires_at < time.time() or not Path(cached.path).is_file():
        MEDIA_CACHE.pop(token, None)
        await callback.answer(
            "Bu video faylining saqlash muddati tugagan. Havolani qayta yuboring.",
            show_alert=True,
        )
        return

    if callback.from_user.id != cached.owner_id:
        await callback.answer("Bu tugma videoni yuklagan foydalanuvchi uchun.", show_alert=True)
        return

    if action == "save":
        await callback.answer("💾 Fayl hujjat sifatida yuborilmoqda...")
        try:
            await bot.send_document(
                chat_id=callback.message.chat.id,
                document=FSInputFile(cached.path, chunk_size=UPLOAD_CHUNK_SIZE),
                caption="💾 Video fayl sifatida saqlandi.\n\n" + MEDIA_CAPTION,
                request_timeout=UPLOAD_TIMEOUT,
            )
        except TelegramAPIError as error:
            logger.warning("Video hujjat sifatida yuborilmadi: %s", error)
            await safe_answer(callback.message, "⚠️ Faylni yuborishda xatolik yuz berdi.")
        return

    if action != "audio":
        await callback.answer("Noma'lum amal.", show_alert=True)
        return

    if token in ACTIVE_MEDIA_ACTIONS:
        await callback.answer("Audio tayyorlanmoqda. Biroz kuting.", show_alert=True)
        return

    if not ffmpeg_available():
        await callback.answer("FFmpeg topilmadi. Audio ajratib bo'lmaydi.", show_alert=True)
        return

    ACTIVE_MEDIA_ACTIONS.add(token)
    await callback.answer("🎵 Video audiosi tayyorlanmoqda...")
    audio_dir: str | None = None
    try:
        DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
        audio_dir = tempfile.mkdtemp(prefix=TEMP_PREFIX + "audio_", dir=str(DOWNLOAD_DIR))
        async with DOWNLOAD_SEMAPHORE:
            audio_path = await asyncio.wait_for(
                asyncio.to_thread(extract_audio_sync, cached.path, audio_dir),
                timeout=DOWNLOAD_TIMEOUT + 10,
            )
        audio_size = os.path.getsize(audio_path)
        if audio_size > MAX_FILE_SIZE:
            raise FileTooLargeError()
        await bot.send_audio(
            chat_id=callback.message.chat.id,
            audio=FSInputFile(audio_path, chunk_size=UPLOAD_CHUNK_SIZE),
            title=cached.title or "TEZ YUKLA audio",
            caption="🎵 Video audiosi tayyor!\n\n📥 @TezYukla08Bot orqali yuklab olindi 🚀",
            request_timeout=UPLOAD_TIMEOUT,
        )
    except FileTooLargeError:
        await safe_answer(callback.message, "❌ Audio fayl hajmi 50 MB dan oshdi.")
    except (TimeoutError, subprocess.TimeoutExpired):
        await safe_answer(callback.message, "⌛ Audio tayyorlash vaqti tugadi. Qayta urinib ko'ring.")
    except (MediaNotFoundError, OSError) as error:
        logger.warning("Video audiosini ajratib bo'lmadi: %s", error)
        await safe_answer(callback.message, "⚠️ Bu videodan audio ajratib bo'lmadi.")
    except TelegramAPIError as error:
        logger.warning("Audio Telegramga yuborilmadi: %s", error)
        await safe_answer(callback.message, "⚠️ Audio yuborishda Telegram xatosi yuz berdi.")
    except Exception:
        logger.exception("Video audiosini ajratishda kutilmagan xato")
        await safe_answer(callback.message, "⚠️ Audio tayyorlashda xatolik yuz berdi.")
    finally:
        ACTIVE_MEDIA_ACTIONS.discard(token)
        if audio_dir:
            shutil.rmtree(audio_dir, ignore_errors=True)


@router.callback_query()
async def unknown_callback_handler(callback: CallbackQuery) -> None:
    # Eski xabarlardagi tugmalar "yuklanmoqda" holatida qotib qolmasligi uchun.
    try:
        await callback.answer()
    except TelegramAPIError:
        pass


# -----------------------------------------------------------------------------
# Ishga tushirish
# -----------------------------------------------------------------------------


async def media_cache_cleanup_loop() -> None:
    """Video callback fayllarini belgilangan muddatdan keyin o'chiradi."""
    while True:
        await asyncio.sleep(300)
        current = time.time()
        expired = [
            token for token, item in MEDIA_CACHE.items()
            if item.expires_at <= current and token not in ACTIVE_MEDIA_ACTIONS
        ]
        for token in expired:
            item = MEDIA_CACHE.pop(token, None)
            if item:
                shutil.rmtree(item.directory, ignore_errors=True)
                logger.info("Video cache muddati tugadi: %s", token)


def cleanup_stale_temp_dirs() -> None:
    """Oldingi to'xtashdan qolgan vaqtinchalik papkalarni tozalaydi."""
    try:
        for item in DOWNLOAD_DIR.iterdir():
            if item.is_dir() and item.name.startswith(TEMP_PREFIX):
                shutil.rmtree(item, ignore_errors=True)
    except OSError:
        logger.warning("Vaqtinchalik papkalarni tozalab bo'lmadi")


async def main() -> None:
    logger.info("TEZ YUKLA ishga tushmoqda...")
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    cleanup_stale_temp_dirs()
    await db.connect()

    if not ffmpeg_available():
        logger.warning(
            "FFmpeg topilmadi. Bot ishga tushadi, ammo media yuklash ishlamaydi."
        )

    dp.include_router(router)

    cache_cleanup_task = asyncio.create_task(media_cache_cleanup_loop())
    try:
        try:
            me = await bot.get_me()
            logger.info("Telegramga ulandi: @%s", me.username)
        except TelegramUnauthorizedError:
            logger.error("BOT_TOKEN noto'g'ri (Unauthorized). .env faylini tekshiring.")
            return
        except TelegramAPIError as error:
            logger.warning("Telegramga hozircha ulanib bo'lmadi: %s", error)

        logger.info("Bot ishga tushdi. Admin ID: %s", ADMIN_ID)
        await dp.start_polling(bot)
    except TelegramUnauthorizedError:
        logger.error("BOT_TOKEN noto'g'ri (Unauthorized). .env faylini tekshiring.")
    finally:
        cache_cleanup_task.cancel()
        await asyncio.gather(cache_cleanup_task, return_exceptions=True)
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("TEZ YUKLA to'xtatildi")
