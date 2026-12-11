"""كارت «ايدي»: صورة البروفايل + كابشن عربي + زرار تفاعل.

تيليجرام مش بيسمح للبوتات تقرا عدّاد الرياكشن الأصلي على الأزرار،
فالعدّاد هنا متخزّن في قاعدة البيانات وبيزيد مع كل دوسة،
واللي بيتغير على الزرار هو النص بتاعه (العرض) لكل الناس.
"""
from __future__ import annotations

import html
import logging
import re

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.types import Message, User

import db, userjson

log = logging.getLogger(__name__)

DEFAULT_EMOJI = "❤️"
EMOJI_KEY = "react_emoji"

# إيموجي واحد: أساسي + ممكن Variation Selector أو ZWJ
_BASE = (
    "\U0001F000-\U0001FAFF"
    "\u2600-\u27BF"
    "\u2B00-\u2BFF"
    "\u2190-\u21FF"
    "\u2300-\u23FF"
    "\u2900-\u297F"
    "\u25A0-\u25FF"
)
EMOJI_ONE = re.compile(f"^[{_BASE}](?:[\uFE0F\u200D][{_BASE}]?)*$")


def is_single_emoji(value: str) -> bool:
    v = (value or "").strip()
    if not v or len(v) > 8:
        return False
    return bool(EMOJI_ONE.match(v))


def current_emoji() -> str:
    return db.get(0, EMOJI_KEY, DEFAULT_EMOJI) or DEFAULT_EMOJI


def set_emoji(value: str) -> None:
    db.set_(0, EMOJI_KEY, value)


MAX_PHOTOS = 10


def wrap_index(index: int, total: int) -> int:
    """تقليب دائري: بعد الآخر يرجع للأول والعكس."""
    if total <= 0:
        return 0
    return index % total


def keyboard(target_id: int, count: int, emoji: str | None = None,
             index: int = 0, total: int = 0) -> InlineKeyboardMarkup:
    emoji = emoji or current_emoji()
    rows = [[
        InlineKeyboardButton(text=f"{count} {emoji}", callback_data=f"idr:{target_id}")
    ]]
    if total > 1:
        pos = wrap_index(index, total)
        rows.append([
            InlineKeyboardButton(text="◀️",
                                 callback_data=f"idp:{target_id}:{pos - 1}"),
            InlineKeyboardButton(text=f"{pos + 1}/{total}",
                                 callback_data=f"idp:{target_id}:{pos}"),
            InlineKeyboardButton(text="▶️",
                                 callback_data=f"idp:{target_id}:{pos + 1}"),
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def position(markup) -> tuple[int, int]:
    """(الصورة الحالية, العدد الكلي) من أزرار الرسالة، عشان الزرار يفضل زي ما هو."""
    if markup is None:
        return 0, 0
    for row in getattr(markup, "inline_keyboard", []):
        for btn in row:
            text = (btn.text or "")
            if "/" in text and (btn.callback_data or "").startswith("idp:"):
                left, _, right = text.partition("/")
                try:
                    return int(left) - 1, int(right)
                except ValueError:
                    return 0, 0
    return 0, 0


def rank_label(chat_rank: str, telegram_status: str) -> str:
    """رتبة العضو في البوت، وإلا حالته في تيليجرام."""
    from ranks import name_of

    if chat_rank:
        return name_of(chat_rank)
    return {
        "creator": "منشئ الجروب",
        "administrator": "مشرف الجروب",
        "member": "عضو",
        "restricted": "مقيّد",
        "left": "مش في الجروب",
        "kicked": "محظور",
    }.get(telegram_status, "عضو")


def caption(group_title: str, user: User, rank: str, messages: int) -> str:
    name = html.escape(user.full_name or "بدون اسم")
    # LRM حوالين المعرف عشان يظهر LTR جوه سطر عربي
    username = f"\u200e@{user.username}\u200e" if user.username else "مفيش"
    title = html.escape(group_title or "المجموعة")
    return (
        f"• أهلاً في . <b>{title}</b> .\n"
        f"┄┄┄┄┄┄┄┄┄┄┄┄┄┄\n"
        f"• <b>الاسم</b> : {name}\n"
        f"• <b>المعرف</b> : {username}\n"
        f"• <b>الايدي</b> : <code>{user.id}</code>\n"
        f"• <b>الرتبة</b> : {html.escape(rank)}\n"
        f"• <b>الرسايل</b> : <code>{messages}</code>"
    )


async def photo_ids(bot, user_id: int) -> list[str]:
    """كل صور البروفايل (أكبر مقاس لكل صورة) بالترتيب."""
    try:
        photos = await bot.get_user_profile_photos(user_id, limit=MAX_PHOTOS)
    except Exception as exc:  # noqa: BLE001
        log.info("profile photos unavailable for %s: %s", user_id, exc)
        return []
    out: list[str] = []
    for sizes in (photos.photos or []):
        if sizes:
            out.append(sizes[-1].file_id)
    return out[:MAX_PHOTOS]


async def best_photo_id(bot, user_id: int) -> str | None:
    """أكبر مقاس لصورة البروفايل، أو None لو مفيش."""
    ids = await photo_ids(bot, user_id)
    return ids[0] if ids else None


async def send_card(
    bot,
    message: Message,
    user: User,
    group_title: str,
    rank: str,
    messages: int,
    *,
    reply_to: bool = True,
) -> None:
    """بيبعت الكارت بصورة، ولو مفيش صورة بيبعت نفس المعلومات نص."""
    count = db.reaction_count(message.chat.id, user.id)
    text = caption(group_title, user, rank, messages)
    ids = await photo_ids(bot, user.id)
    kb = keyboard(user.id, count, index=0, total=len(ids))

    # مرآة JSON: بتتحدث كل مرة الكارت بيظهر
    userjson.write(user.id, {
        "id": int(user.id),
        "full_name": user.full_name or "",
        "username": user.username or "",
        "chat_id": int(message.chat.id),
        "rank": db.rank_of(message.chat.id, user.id),
        "rank_label": rank,
        "messages": int(messages),
        "photos": len(ids),
        "updated_at": userjson._now(),
    })

    if ids:
        try:
            await message.reply_photo(
                ids[0],
                caption=text,
                parse_mode="HTML",
                reply_markup=kb,
                reply_to_message_id=message.message_id if reply_to else None,
            )
            return
        except Exception as exc:  # noqa: BLE001
            log.info("send photo card failed (%s), falling back to text", exc)

    await message.reply(text, parse_mode="HTML", reply_markup=kb,
                        disable_web_page_preview=True)
