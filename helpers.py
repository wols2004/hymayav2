"""أدوات مشتركة للهاندلرات."""
from __future__ import annotations

from dataclasses import dataclass, field

from aiogram import Bot
from aiogram.types import Message

import db, ranks, texts


@dataclass
class Ctx:
    bot: Bot
    message: Message
    action: str = ""
    arg: str = ""
    rest: str = ""
    data: dict = field(default_factory=dict)

    @property
    def chat_id(self) -> int:
        return self.message.chat.id

    @property
    def user_id(self) -> int:
        return self.message.from_user.id if self.message.from_user else 0

    @property
    def is_group(self) -> bool:
        return self.message.chat.type in ("group", "supergroup")

    @property
    def text(self) -> str:
        return self.message.text or ""

    async def reply(self, text: str, **kw) -> Message | bool:
        kw.setdefault("parse_mode", "HTML")
        kw.setdefault("disable_web_page_preview", True)
        try:
            return await self.message.reply(text, **kw)
        except Exception:  # noqa: BLE001
            return False


def member_status(member) -> str:
    """حالة العضو كنص عادي (aiogram بيرجّع Enum في النسخ الجديدة)."""
    status = getattr(member, "status", "")
    return str(getattr(status, "value", status))


def mention(user_id: int, name: str) -> str:
    safe = (name or "عضو").replace("<", "").replace(">", "")
    return f'<a href="tg://user?id={user_id}">{safe}</a>'


def name_of(user_id: int) -> str:
    row = db.one("SELECT first_name FROM users WHERE user_id=?", (user_id,))
    return str(row["first_name"]) if row and row["first_name"] else str(user_id)


async def staff(ctx: Ctx) -> bool:
    """هل المستخدم إداري؟ (بيرد لو لأ)"""
    if await ranks.is_staff(ctx.message, ctx.user_id):
        return True
    await ctx.reply(texts.NO_PERMISSION)
    return False


async def owner_only(ctx: Ctx) -> bool:
    from config import cfg
    if cfg.is_owner(ctx.user_id):
        return True
    await ctx.reply("🚫 الأمر ده لمالك البوت بس.")
    return False


def parse_target(message: Message) -> tuple[int, str] | None:
    """العضو المستهدف: بالرد عليه، أو بالايدي في نص الرسالة."""
    rt = message.reply_to_message
    if rt and rt.from_user:
        return rt.from_user.id, rt.from_user.full_name
    parts = (message.text or "").split()
    for part in reversed(parts):
        if part.lstrip("-").isdigit() and len(part.lstrip("-")) >= 5:
            uid = int(part)
            return uid, name_of(uid)
    return None


async def require_target(ctx: Ctx) -> tuple[int, str] | None:
    target = parse_target(ctx.message)
    if target is None:
        await ctx.reply(texts.NEED_REPLY)
    return target


def arg_after(message: Message, trigger_words: int) -> str:
    """النص اللي بعد الأمر."""
    parts = (message.text or "").split(maxsplit=trigger_words)
    return parts[trigger_words].strip() if len(parts) > trigger_words else ""


def can_act_on(ctx: Ctx, target_id: int) -> bool:
    """حماية: مينفعش تتصرف في حد أعلى منك أو في نفسك."""
    if target_id == ctx.user_id:
        return False
    return True
