"""اختبار تشغيل: بيمرر تحديثات حقيقية على الـDispatcher من غير شبكة.

بيتحقق إن كل أمر مسجل بيوصل لهاندلر، وإن البوت بيرد فعلًا.
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from datetime import datetime

os.environ.setdefault("TOKEN", "123456:TEST")
os.environ.setdefault("ADMIN_ID", "999")
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from aiogram import Bot                      # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.methods import TelegramMethod   # noqa: E402
from aiogram.types import (                  # noqa: E402
    CallbackQuery, Chat, ChatFullInfo, ChatMemberAdministrator,
    ChatMemberMember, ChatMemberOwner, ChatPhoto, Message, PhotoSize, Update,
    User, UserProfilePhotos,
)

from dispatch import get_actions  # noqa: E402
from registry import TRIGGERS              # noqa: E402
import db                             # noqa: E402

BOT_ID = 123456                                # من التوكن 123456:TEST
CHAT_ID = -1001234567890
USER_ID = 555
OWNER_ID = 999

sent: list[str] = []
deleted: list[int] = []
restricted: list[tuple[int, bool]] = []
photos_sent: list[tuple[str, str]] = []      # (file_id, caption)
copied: list[tuple[int, int, int]] = []       # (إلى, من, message_id) — CopyMessage
pinned: list[int] = []                        # PinChatMessage
left: list[int] = []                          # LeaveChat
banned_in: list[tuple[int, int]] = []         # (chat_id, user_id) — BanChatMember
media_edits: list[tuple[str, str]] = []       # (file_id, caption) بعد edit_media
photo_count = {"value": 1}                    # عدد صور البروفايل
dev_chat = {"ok": True}                       # هل حساب المطور بيتجاب من تيليجرام
sub_state = {"value": False}                  # مشترك في قناة السورس؟
sub_extra = {"value": False}                  # مشترك في القناة التانية (-1009999)؟
bot_admin = {"ok": True, "missing": []}       # البوت أدمن في المجموعة؟
markup_links: list[list[tuple[str, str]]] = []  # (نص الزرار, اللينك)
answers: list[tuple[str, bool]] = []          # ردود الكولباك (نص, تنبيه)
photo_chats: list[int] = []                   # الشات اللي اتبعت له SendPhoto
markups: list[list[str]] = []                # نص أزرار آخر رسالة/تعديل
markup_data: list[list[str]] = []             # callback_data لكل زرار
has_photo = {"value": True}
STATS = {"checks": 0}


class FakeSession(BaseSession):
    """جلسة بتقلد تيليجرام: بترجع ردود ثابتة وبتسجل اللي اتبعت."""

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout=None):
        name = type(method).__name__
        if name == "GetMe":
            return User(id=1, is_bot=True, first_name="GuardBot", username="guardbot")
        if name == "CopyMessage":
            copied.append((int(getattr(method, "chat_id", CHAT_ID)),
                           int(getattr(method, "from_chat_id", CHAT_ID)),
                           int(getattr(method, "message_id", 0))))
        if name == "PinChatMessage":
            pinned.append(int(getattr(method, "chat_id", CHAT_ID)))
            return True
        if name == "LeaveChat":
            left.append(int(getattr(method, "chat_id", CHAT_ID)))
            return True
        if name in ("SendMessage", "EditMessageText", "CopyMessage"):
            sent.append(getattr(method, "text", ""))
            rm = getattr(method, "reply_markup", None)
            if rm is not None:
                markups.append([b.text for row in rm.inline_keyboard for b in row])
                markup_data.append([b.callback_data or "" for row in rm.inline_keyboard
                                    for b in row])
                markup_links.append([(b.text, b.url) for row in rm.inline_keyboard
                                     for b in row])
            return Message(
                message_id=1,
                date=datetime.now(),
                chat=Chat(id=getattr(method, "chat_id", CHAT_ID), type="supergroup"),
                text=getattr(method, "text", ""),
            )
        if name == "GetChat":
            target = getattr(method, "chat_id", "")
            if isinstance(target, int):
                # معلومات مجموعة (كارت التفعيل)
                return ChatFullInfo.model_construct(
                    id=target, type="supergroup", title="مجموعة الاختبار",
                    description="وصف المجموعة",
                    photo=ChatPhoto.model_construct(
                        small_file_id="GROUP_SMALL", small_file_unique_id="gs1",
                        big_file_id="GROUP_BIG", big_file_unique_id="gb1"),
                )
            if "nope" in str(target):
                raise RuntimeError("chat not found")
            if "SourceHouda" in str(target):
                return ChatFullInfo.model_construct(
                    id=555000, type="channel", title="قناة السورس",
                    username="SourceHouda")
            if not dev_chat["ok"]:
                raise RuntimeError("chat not found")
            # model_construct مش بيفلتر الحقول المطلوبة، فبيشتغل مع أي نسخة aiogram
            return ChatFullInfo.model_construct(
                id=777000, type="private", username="sw_of", first_name="حودا",
                photo=ChatPhoto.model_construct(
                    small_file_id="DEV_SMALL", small_file_unique_id="ds1",
                    big_file_id="DEV_BIG", big_file_unique_id="db1"),
            )
        if name == "GetChatMember":
            uid = getattr(method, "user_id", 0)
            target = str(getattr(method, "chat_id", ""))
            if target == "-1009999" and not sub_extra["value"]:
                raise RuntimeError("Bad Request: user not found")
            if "SourceHouda" in target:
                if not sub_state["value"]:
                    raise RuntimeError("Bad Request: user not found")
                return ChatMemberMember.model_construct(
                    user=User(id=uid, is_bot=False, first_name="محمود"),
                    status="member")
            if uid == BOT_ID:     # البوت نفسه في المجموعة
                if not bot_admin["ok"]:
                    return ChatMemberMember.model_construct(
                        user=User(id=1, is_bot=True, first_name="GuardBot"),
                        status="member")
                rights = {"can_delete_messages": True, "can_restrict_members": True,
                          "can_pin_messages": True, "can_invite_users": True,
                          "can_manage_chat": True}
                for field in bot_admin["missing"]:
                    rights[field] = False
                return ChatMemberAdministrator.model_construct(
                    user=User(id=1, is_bot=True, first_name="GuardBot"),
                    status="administrator", **rights)
            if uid == OWNER_ID:
                return ChatMemberOwner(user=User(id=uid, is_bot=False, first_name="Owner"),
                                       is_anonymous=False)
            return ChatMemberMember(user=User(id=uid, is_bot=False, first_name="User"))
        if name == "DeleteMessage":
            deleted.append(getattr(method, "message_id", 0))
            return True
        if name == "RestrictChatMember":
            perms = getattr(method, "permissions", None)
            restricted.append((getattr(method, "user_id", 0),
                               bool(getattr(perms, "can_send_messages", True))))
            return True
        if name == "BanChatMember":
            banned_in.append((int(getattr(method, "chat_id", CHAT_ID)),
                              int(getattr(method, "user_id", 0))))
            return True
        if name == "UnbanChatMember":
            return True
        if name == "GetChatMemberCount":
            return 42
        if name == "GetUserProfilePhotos":
            if not has_photo["value"] or photo_count["value"] <= 0:
                return UserProfilePhotos(total_count=0, photos=[])
            sets = [[PhotoSize(file_id=f"PHOTO_{i + 1}", file_unique_id=f"u{i}",
                               width=800, height=800)]
                    for i in range(photo_count["value"])]
            return UserProfilePhotos(total_count=len(sets), photos=sets)
        if name == "SendPhoto":
            cap = getattr(method, "caption", "") or ""
            photos_sent.append((getattr(method, "photo", ""), cap))
            photo_chats.append(getattr(method, "chat_id", CHAT_ID))
            rm = getattr(method, "reply_markup", None)
            if rm is not None:
                markups.append([b.text for row in rm.inline_keyboard for b in row])
                markup_data.append([b.callback_data or "" for row in rm.inline_keyboard
                                    for b in row])
                markup_links.append([(b.text, b.url) for row in rm.inline_keyboard
                                     for b in row])
            sent.append(cap)
            return Message(message_id=3, date=datetime.now(),
                           chat=Chat(id=CHAT_ID, type="supergroup"), caption=cap)
        if name == "AnswerCallbackQuery":
            answers.append((getattr(method, "text", "") or "",
                            bool(getattr(method, "show_alert", False))))
            return True
        if name == "EditMessageMedia":
            media = getattr(method, "media", None)
            media_edits.append((getattr(media, "media", ""),
                                getattr(media, "caption", "")))
            rm = getattr(method, "reply_markup", None)
            if rm is not None:
                markups.append([b.text for row in rm.inline_keyboard for b in row])
            return Message(message_id=3, date=datetime.now(),
                           chat=Chat(id=CHAT_ID, type="supergroup"),
                           caption=getattr(media, "caption", ""))
        if name == "EditMessageReplyMarkup":
            rm = getattr(method, "reply_markup", None)
            if rm is not None:
                markups.append([b.text for row in rm.inline_keyboard for b in row])
            return True
        if name in ("SendAudio", "SendPhoto", "SendDocument", "SendVideo"):
            sent.append(f"[{name}]")
            return Message(message_id=2, date=datetime.now(),
                           chat=Chat(id=CHAT_ID, type="supergroup"))
        if name == "ExportChatInviteLink":
            return "https://t.me/+testlink"
        return True

    async def stream_content(self, *args, **kwargs):
        raise NotImplementedError

    async def close(self) -> None:
        return None


def make_bot() -> Bot:
    bot = Bot(token="123456:TEST")
    bot.session = FakeSession()
    return bot


def msg(text: str, reply_to: Message | None = None, uid: int = USER_ID) -> Update:
    m = Message(
        message_id=10,
        date=datetime.now(),
        chat=Chat(id=CHAT_ID, type="supergroup", title="مجموعة الاختبار"),
        from_user=User(id=uid, is_bot=False, first_name="محمود"),
        text=text,
        reply_to_message=reply_to,
    )
    return Update(update_id=1, message=m)


def peer() -> Message:
    return Message(
        message_id=9,
        date=datetime.now(),
        chat=Chat(id=CHAT_ID, type="supergroup"),
        from_user=User(id=777, is_bot=False, first_name="عضو"),
        text="اهلا",
    )


# (النص, هل ينفذها المالك؟)
CASES = [
    ("تفعيل", False),
    ("الاوامر", False),
    ("الاعدادات", False),
    ("الاعدادات", True),
    ("قفل الروابط", True),
    ("فتح الروابط", True),
    ("قفل البصمات", True),
    ("قفل الكل", True),
    ("فتح الكل", True),
    ("الاحصائيات", False),
    ("ايدي", False),
    ("نقاطي", False),
    ("لعبة", False),
    ("الوقت", False),
    ("الرياضيات 12*8", False),
    ("زخرفة نص", False),
    ("عكس مرحبا", False),
    ("اضف رد س لا", True),
    ("الردود", False),
    ("حذف رد س", True),
    ("وضع ترحيب أهلاً {name}", True),
    ("تفعيل الترحيب", True),
    ("الترحيب", False),
    ("قناة الاشتراك", False),
    ("اذاعه رسالة تجربة", True),
    ("الرتب", True),
    ("الادمنية", False),
    ("مسح المحظورين", True),
    ("كشف البوت", False),
    ("السورس", False),
    ("رتبتي", False),
    ("المجموعات", False),
    ("غ1", False),
    ("مدري", False),
    ("هلو", False),
    ("وضع اسم بوت تجربة", True),
    ("تعيين قناة الاشتراك @testchan", True),
    ("قفل التوجيه", True),
    ("فتح التوجيه", True),
    ("تعطيل الاعضاء", True),
    ("تفعيل الاعضاء", True),
    ("تفعيل الالعاب", True),
    ("مسح الردود", True),
    ("الردود العامه", False),
    ("اضف امر تجربة رد", True),
    ("الاوامر المضافه", False),
    ("قائمة المنع", False),
    ("مسح قائمة المنع", True),
    ("تحشيش", False),
    ("اسئله", False),
    ("معاني", False),
    ("زخرف", False),
    ("جهاتي", False),
    ("لقبي", False),
    ("كتم لمدة 10", True),
    ("الغاء الكتم", True),
    ("تثبيت", True),
    ("الغاء التثبيت", True),
    ("مسح", True),
    ("تصميت الكل", True),
    ("رفع التصميت", True),
    ("تقييد", True),
    ("الغاء التقييد", True),
    ("طرد", True),
    ("الغاء الحظر", True),
    ("رابط الحذف", True),
    ("المشتركين", False),
    ("عدد الميديا", False),
    ("رسائلي", False),
    ("صورتي", False),
    ("كشف", True),
    ("القوانين", False),
    ("ضع قوانين ممنوع السبام", True),
    ("تعيين رد التواصل كلمني خاص", True),
    ("مسح القوانين", True),
    ("ضع اسم مجموعة جديدة", True),
    ("وضع اسم مجموعة تانية", True),
    ("ضع وصف وصف تجريبي", True),
    ("وضع وصف وصف تاني", True),
    ("تنظيف 20", True),
    ("/rmsg 5", True),
    ("بيع نقودي 10", False),
    ("بيع نقاطي 5", False),
    ("تدان", False),
]


async def run() -> int:
    # عدّاد لكل سطر نتيجة (PASS/FAIL/SILENT) عشان الإجمالي يتحسب لوحده
    import builtins

    real_print = builtins.print

    def print(*args, **kwargs):  # noqa: A001
        real_print(*args, **kwargs)
        first = str(args[0]) if args else ""
        if first.startswith(("PASS", "FAIL", "SILENT")):
            STATS["checks"] += 1

    from main import build

    db.init()

    # مسجل لكل استعلام بيمر على طبقة التخزين (عشان نتأكد إنه صالح لـ Postgres)
    class _Recorder:
        def __init__(self, inner):
            self.inner = inner
            self.sqls = []

        @property
        def name(self):
            return self.inner.name

        def execute(self, sql, params=()):
            self.sqls.append(sql)
            return self.inner.execute(sql, params)

        def query(self, sql, params=()):
            self.sqls.append(sql)
            return self.inner.query(sql, params)

        def close(self):
            return self.inner.close()

    recorder = _Recorder(db.backend())
    db._backend = recorder

    bot, dp = build()
    await bot.session.close()
    bot.session = FakeSession()

    actions = get_actions()
    no_handler = sorted({v[0] for v in TRIGGERS.values()} - set(actions))
    print(f"triggers: {len(TRIGGERS)}  actions: {len(actions)}  "
          f"handlers مفقودة: {len(no_handler)}")
    if no_handler:
        print("  ", no_handler)

    failures = 0
    # ندي المستخدم نقاط عشان نختبر بيع النقاط
    db.bump_counter(CHAT_ID, f"points:{USER_ID}", 50)

    # أوامر متوقع إنها ساكتة بنفس منطق الأصل (كلمات جولة اللعبة)
    EXPECTED_SILENT = {"تدان"}

    for text, as_owner in CASES:
        before = len(sent)
        uid = OWNER_ID if as_owner else USER_ID
        try:
            await dp.feed_update(bot, msg(text, uid=uid))
        except Exception as exc:  # noqa: BLE001
            print(f"FAIL  {text!r}: {exc}")
            failures += 1
            continue
        replied = len(sent) > before
        if text in EXPECTED_SILENT:
            ok = not replied
            print(f"{'PASS' if ok else 'FAIL'}  {text!r} (ساكت زي الأصل)")
            failures += 0 if ok else 1
            continue
        print(f"{'PASS' if replied else 'SILENT'}  {text!r} -> {sent[-1][:60] if replied else ''}")
        if not replied:
            failures += 1

    # أمر إداري بالرد على عضو
    before = len(sent)
    await dp.feed_update(bot, msg("حظر", reply_to=peer()))
    print(f"{'PASS' if len(sent) > before else 'FAIL'}  'حظر' (بالرد)")
    failures += 0 if len(sent) > before else 1

    before = len(sent)
    await dp.feed_update(bot, msg("رفع ادمن", reply_to=peer()))
    print(f"{'PASS' if len(sent) > before else 'FAIL'}  'رفع ادمن' (بالرد)")
    failures += 0 if len(sent) > before else 1

    # ---------------- المرحلة 2: الحماية الفعلية ----------------
    print("\n--- اختبار الحماية ---")
    db.set_(CHAT_ID, "lock:links", "on:delete")
    import cache as _cache
    _cache.invalidate(f"settings:{CHAT_ID}")
    deleted.clear()
    await dp.feed_update(bot, msg("شوف الرابط ده https://example.com"))
    ok = len(deleted) > 0
    print(f"{'PASS' if ok else 'FAIL'}  قفل الروابط حذف الرسالة")
    failures += 0 if ok else 1

    db.set_(CHAT_ID, "lock:links", "off")
    _cache.invalidate(f"settings:{CHAT_ID}")
    deleted.clear()
    await dp.feed_update(bot, msg("شوف الرابط ده https://example.com"))
    ok = len(deleted) == 0
    print(f"{'PASS' if ok else 'FAIL'}  فتح الروابط ساب الرسالة")
    failures += 0 if ok else 1

    # المالك مستثنى من الأقفال
    db.set_(CHAT_ID, "lock:links", "on:delete")
    _cache.invalidate(f"settings:{CHAT_ID}")
    _cache.clear()
    deleted.clear()
    await dp.feed_update(bot, msg("https://example.com", uid=OWNER_ID))
    ok = len(deleted) == 0
    print(f"{'PASS' if ok else 'FAIL'}  المالك مستثنى من القفل")
    failures += 0 if ok else 1
    db.set_(CHAT_ID, "lock:links", "off")
    _cache.clear()

    # الترحيب عند دخول عضو
    db.set_group_field(CHAT_ID, "welcome_on", 1)
    db.set_group_field(CHAT_ID, "welcome_text", "أهلاً {name} في {chat}")
    before = len(sent)
    newbie = Message(message_id=11, date=datetime.now(),
                     chat=Chat(id=CHAT_ID, type="supergroup", title="مجموعة الاختبار"),
                     from_user=User(id=888, is_bot=False, first_name="عضو جديد"),
                     new_chat_members=[User(id=888, is_bot=False, first_name="عضو جديد")])
    await dp.feed_update(bot, Update(update_id=2, message=newbie))
    ok = len(sent) > before and "عضو جديد" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  الترحيب بالعضو الجديد")
    failures += 0 if ok else 1

    # ---------------- المرحلة 3: هرم الرتب ----------------
    print("\n--- اختبار الرتب ---")
    import ranks as _ranks
    order = [r.key for r in _ranks.RANKS]
    expected = ["owner", "developer", "creator_primary", "creator", "manager",
                "admin", "vip", "sourcedev"]
    ok = order == expected
    print(f"{'PASS' if ok else 'FAIL'}  ترتيب الرتب: {order}")
    failures += 0 if ok else 1

    levels = {r.key: r.level for r in _ranks.RANKS}
    ok = (levels["developer"] > levels["creator_primary"] > levels["creator"]
          > levels["manager"] > levels["admin"] > levels["vip"])
    print(f"{'PASS' if ok else 'FAIL'}  المستويات: {levels}")
    failures += 0 if ok else 1

    peer_id = 777
    before = len(sent)
    await dp.feed_update(bot, msg("رفع منشئ اساسي", reply_to=peer(), uid=OWNER_ID))
    stored = db.rank_of(CHAT_ID, peer_id)
    ok = stored == "creator_primary" and len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  رفع منشئ اساسي -> {stored}")
    failures += 0 if ok else 1

    await dp.feed_update(bot, msg("رفع منشئ", reply_to=peer(), uid=OWNER_ID))
    stored = db.rank_of(CHAT_ID, peer_id)
    ok = stored == "creator"
    print(f"{'PASS' if ok else 'FAIL'}  رفع منشئ (رتبة منفصلة) -> {stored}")
    failures += 0 if ok else 1

    await dp.feed_update(bot, msg("رفع منشئ اساسي", reply_to=peer(), uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("قائمه المنشئين الاساسي", uid=OWNER_ID))
    ok = len(sent) > before and "منشئ اساسي" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  قائمة المنشئين الاساسي")
    failures += 0 if ok else 1

    # الحماية: عضو عادي (مستوى 0) ميقدرش يرفع رتبة
    await dp.feed_update(bot, msg("رفع منشئ اساسي", reply_to=peer(), uid=USER_ID))
    stored = db.rank_of(CHAT_ID, peer_id)
    ok = stored == "creator_primary"
    print(f"{'PASS' if ok else 'FAIL'}  عضو عادي مرفض (الرتبة زي ما هي: {stored})")
    failures += 0 if ok else 1

    # ---------------- المرحلة 4: قائمة الأوامر بالأزرار ----------------
    print("\n--- اختبار قائمة الاوامر ---")
    import helpmenu
    kb = helpmenu.main_kb()
    labels = [[b.text for b in row] for row in kb.inline_keyboard]
    expected_rows = [
        ["{1}", "{2}"], ["{3}", "{4}"], ["{5}", "{6}"],
        ["{ م المطور }", "{ الالعاب }"], ["{ اوامر التسليه }"],
        ["{ الفتح / القفل }", "{ التفعيل / التعطيل }"], ["قناه السورس"],
    ]
    ok = labels == expected_rows
    print(f"{'PASS' if ok else 'FAIL'}  شكل الأزرار {len(labels)} صف")
    if not ok:
        print("   got:", labels)
    failures += 0 if ok else 1

    url_ok = any(getattr(b, "url", None) for row in kb.inline_keyboard for b in row)
    print(f"{'PASS' if url_ok else 'FAIL'}  زرار قناه السورس URL")
    failures += 0 if url_ok else 1

    sizes = {k: len(v.body()) for k, v in helpmenu.SECTIONS.items()}
    ok = all(0 < n <= 4096 for n in sizes.values())
    print(f"{'PASS' if ok else 'FAIL'}  كل الأقسام جوه حد تيليجرام: {sizes}")
    failures += 0 if ok else 1

    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=USER_ID))
    ok = len(sent) > before and "اوامر البوت الرئيسيه" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  «الاوامر» بيرد بالقائمة")
    failures += 0 if ok else 1

    for sec in ("protect", "admin", "fun", "toggles"):
        cb2 = CallbackQuery(id="2", from_user=User(id=USER_ID, is_bot=False, first_name="محمود"),
                            chat_instance="1", data=f"h:s:{sec}",
                            message=Message(message_id=30, date=datetime.now(),
                                            chat=Chat(id=CHAT_ID, type="supergroup"),
                                            text="الاوامر"))
        before = len(sent)
        await dp.feed_update(bot, Update(update_id=10, callback_query=cb2))
        ok = len(sent) > before
        print(f"{'PASS' if ok else 'FAIL'}  قسم {sec}")
        failures += 0 if ok else 1

    cb3 = CallbackQuery(id="3", from_user=User(id=USER_ID, is_bot=False, first_name="محمود"),
                        chat_instance="1", data="h:main",
                        message=Message(message_id=30, date=datetime.now(),
                                        chat=Chat(id=CHAT_ID, type="supergroup"),
                                        text="قسم"))
    before = len(sent)
    await dp.feed_update(bot, Update(update_id=11, callback_query=cb3))
    ok = len(sent) > before and "اوامر البوت الرئيسيه" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  زرار الرجوع للقائمة")
    failures += 0 if ok else 1

    # ---------------- المرحلة 5: كارت الايدي ----------------
    print("\n--- اختبار كارت الايدي ---")
    import cards as _cards
    _cards.set_emoji(_cards.DEFAULT_EMOJI)
    has_photo["value"] = True
    photos_sent.clear()
    markups.clear()
    target_peer = User(id=4242, is_bot=False, first_name="سارة", username="sara_x")
    reply_msg = Message(message_id=9, date=datetime.now(),
                        chat=Chat(id=CHAT_ID, type="supergroup"),
                        from_user=target_peer, text="hi")
    db.bump_member(CHAT_ID, 4242, 250)
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))

    ok = bool(photos_sent) and photos_sent[-1][0] == "PHOTO_1"
    print(f"{'PASS' if ok else 'FAIL'}  الكارت بيتبعت بصورة البروفايل")
    failures += 0 if ok else 1

    cap = photos_sent[-1][1] if photos_sent else ""
    checks = {
        "الاسم": "سارة" in cap,
        "المعرف": "@sara_x" in cap.replace("\u200e", ""),
        "الايدي": "4242" in cap,
        "الرتبة": "الرتبة" in cap,
        "الرسايل": "250" in cap,
        "عنوان المجموعة": "مجموعة الاختبار" in cap,
        "كله عربي": "UserName" not in cap and "MsGs" not in cap,
    }
    bad = [k for k, v in checks.items() if not v]
    print(f"{'PASS' if not bad else 'FAIL'}  محتوى الكابشن عربي: {bad or 'تمام'}")
    failures += 0 if not bad else 1

    ok = bool(markups) and markups[-1] == ["0 ❤️"]
    print(f"{'PASS' if ok else 'FAIL'}  زرار التفاعل الافتراضي: {markups[-1] if markups else None}")
    failures += 0 if ok else 1

    # صورة مش متاحة -> نص بنفس المعلومات ونفس الزرار
    has_photo["value"] = False
    photos_sent.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = (not photos_sent) and len(sent) > before and "سارة" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  مفيش صورة -> بيرجع نص")
    failures += 0 if ok else 1
    has_photo["value"] = True

    # الدوس على الزرار بيزود العدّاد
    db.execute("DELETE FROM reactions WHERE chat_id=? AND target_id=?", (CHAT_ID, 4242))
    card_msg = Message(message_id=50, date=datetime.now(),
                       chat=Chat(id=CHAT_ID, type="supergroup"), text="كارت")
    for expected in (1, 2):
        cb4 = CallbackQuery(id=f"r{expected}", from_user=User(id=USER_ID, is_bot=False,
                                                             first_name="محمود"),
                            chat_instance="1", data="idr:4242", message=card_msg)
        await dp.feed_update(bot, Update(update_id=20 + expected, callback_query=cb4))
        got = db.reaction_count(CHAT_ID, 4242)
        ok = got == expected and markups[-1] == [f"{expected} ❤️"]
        print(f"{'PASS' if ok else 'FAIL'}  دوسة رقم {expected} -> {markups[-1]}")
        failures += 0 if ok else 1

    # تسمية الرتبة
    import ranks as _rk
    cases = {
        ("creator_primary", "member"): "منشئ اساسي",
        ("creator", "member"): "منشئ",
        ("manager", "member"): "مدير",
        ("admin", "member"): "ادمن",
        ("vip", "member"): "مميز",
        ("", "member"): "عضو",
        ("", "administrator"): "مشرف الجروب",
        ("", "creator"): "منشئ الجروب",
    }
    bad = [(k, _cards.rank_label(*k), v) for k, v in cases.items()
           if _cards.rank_label(*k) != v]
    print(f"{'PASS' if not bad else 'FAIL'}  تسمية الرتب بالعربي: {bad or 'تمام'}")
    failures += 0 if not bad else 1

    # تغيير الإيموجي بواسطة إداري
    before = len(sent)
    await dp.feed_update(bot, msg("اضف تفاعل 🔥", uid=OWNER_ID))
    ok = _cards.current_emoji() == "🔥" and len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  الإداري غيّر الإيموجي -> {_cards.current_emoji()}")
    failures += 0 if ok else 1

    cb5 = CallbackQuery(id="r3", from_user=User(id=USER_ID, is_bot=False, first_name="محمود"),
                        chat_instance="1", data="idr:4242", message=card_msg)
    await dp.feed_update(bot, Update(update_id=30, callback_query=cb5))
    ok = markups[-1] == ["3 🔥"]
    print(f"{'PASS' if ok else 'FAIL'}  الإيموجي الجديد بان على كارت قديم: {markups[-1]}")
    failures += 0 if ok else 1

    # عضو عادي مرفوض
    _cards.set_emoji("❤️")
    before = len(sent)
    await dp.feed_update(bot, msg("اضف تفاعل 💎", uid=USER_ID))
    ok = _cards.current_emoji() == "❤️" and ("للإدارة" in sent[-1] or "الإدارة" in sent[-1])
    print(f"{'PASS' if ok else 'FAIL'}  عضو عادي مرفوض ({_cards.current_emoji()})")
    failures += 0 if ok else 1

    # إيموجي غلط
    for bad_arg in ("اضف تفاعل كلمة", "اضف تفاعل"):
        before = len(sent)
        await dp.feed_update(bot, msg(bad_arg, uid=OWNER_ID))
        ok = _cards.current_emoji() == "❤️" and "إيموجي" in sent[-1]
        print(f"{'PASS' if ok else 'FAIL'}  إيموجي غير صالح مرفوض: {bad_arg!r}")
        failures += 0 if ok else 1

    # أزرار اللوحة
    cb = CallbackQuery(id="1", from_user=User(id=OWNER_ID, is_bot=False, first_name="Owner"),
                       chat_instance="1", data="p:locks",
                       message=Message(message_id=20, date=datetime.now(),
                                       chat=Chat(id=CHAT_ID, type="supergroup"),
                                       text="لوحة"))
    before = len(sent)
    await dp.feed_update(bot, Update(update_id=3, callback_query=cb))
    ok = len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  زر «الأقفال» في اللوحة")
    failures += 0 if ok else 1

    # ---------------- المرحلة 8ب: تقليب صور البروفايل ----------------
    print("\n--- اختبار تقليب صور البروفايل ---")
    import userjson as _uj

    photo_count["value"] = 4
    db.execute("DELETE FROM reactions WHERE chat_id=? AND target_id=?", (CHAT_ID, 4242))
    photos_sent.clear()
    media_edits.clear()
    markups.clear()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = (bool(photos_sent) and photos_sent[-1][0] == "PHOTO_1"
          and markups[-1] == ["0 ❤️", "◀️", "1/4", "▶️"])
    print(f"{'PASS' if ok else 'FAIL'}  أول صورة + أسهم 1/4: {markups[-1] if markups else None}")
    failures += 0 if ok else 1

    card_caption = photos_sent[-1][1] if photos_sent else ""
    card = Message(message_id=51, date=datetime.now(),
                   chat=Chat(id=CHAT_ID, type="supergroup"),
                   caption=card_caption, text=None)

    async def press(data: str) -> None:
        cb = CallbackQuery(id="p1", from_user=User(id=USER_ID, is_bot=False,
                                                   first_name="محمود"),
                           chat_instance="1", data=data, message=card)
        await dp.feed_update(bot, Update(update_id=30, callback_query=cb))

    # ▶️ للأمام
    media_edits.clear()
    markups.clear()
    await press("idp:4242:1")
    ok = (media_edits and media_edits[-1][0] == "PHOTO_2"
          and media_edits[-1][1] == card_caption
          and markups[-1] == ["0 ❤️", "◀️", "2/4", "▶️"])
    print(f"{'PASS' if ok else 'FAIL'}  ▶️ راحت للتانية والكابشن والزرار زي ما هما")
    failures += 0 if ok else 1

    # ◀️ للخلف
    await press("idp:4242:0")
    ok = media_edits[-1][0] == "PHOTO_1" and markups[-1][2] == "1/4"
    print(f"{'PASS' if ok else 'FAIL'}  ◀️ رجعت للأولى")
    failures += 0 if ok else 1

    # ◀️ من أول صورة -> بتلف للآخر
    await press("idp:4242:-1")
    ok = media_edits[-1][0] == "PHOTO_4" and markups[-1][2] == "4/4"
    print(f"{'PASS' if ok else 'FAIL'}  ◀️ من الأولى بتلف لـ 4/4")
    failures += 0 if ok else 1

    # ▶️ من آخر صورة -> بتلف للأول
    await press("idp:4242:4")
    ok = media_edits[-1][0] == "PHOTO_1" and markups[-1][2] == "1/4"
    print(f"{'PASS' if ok else 'FAIL'}  ▶️ من الآخر بتلف لـ 1/4")
    failures += 0 if ok else 1

    # دوسة تفاعل بعد التقليب: العدّاد بيتحدث والأسهم بتفضل
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    live_card = Message(
        message_id=52, date=datetime.now(),
        chat=Chat(id=CHAT_ID, type="supergroup"), caption=card_caption,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="0 ❤️", callback_data="idr:4242")],
            [InlineKeyboardButton(text="◀️", callback_data="idp:4242:-1"),
             InlineKeyboardButton(text="1/4", callback_data="idp:4242:0"),
             InlineKeyboardButton(text="▶️", callback_data="idp:4242:1")],
        ]))
    cb5 = CallbackQuery(id="r9", from_user=User(id=USER_ID, is_bot=False,
                                                first_name="محمود"),
                        chat_instance="1", data="idr:4242", message=live_card)
    await dp.feed_update(bot, Update(update_id=40, callback_query=cb5))
    ok = markups[-1] == ["1 ❤️", "◀️", "1/4", "▶️"] and db.reaction_count(CHAT_ID, 4242) == 1
    print(f"{'PASS' if ok else 'FAIL'}  التفاعل شغال مع الأسهم: {markups[-1]}")
    failures += 0 if ok else 1

    # صورة واحدة -> مفيش أسهم
    photo_count["value"] = 1
    markups.clear()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = markups[-1] == ["1 ❤️"]
    print(f"{'PASS' if ok else 'FAIL'}  صورة واحدة -> مفيش أسهم: {markups[-1] if markups else None}")
    failures += 0 if ok else 1

    # مفيش صور خالص -> نص ومفيش أسهم
    has_photo["value"] = False
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = len(sent) > before and markups[-1] == ["1 ❤️"]
    print(f"{'PASS' if ok else 'FAIL'}  مفيش صور -> نص ومفيش أسهم")
    failures += 0 if ok else 1
    has_photo["value"] = True

    # مرآة JSON لكل مستخدم
    photo_count["value"] = 4
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    data = _uj.read(4242) or {}
    need = {"id", "full_name", "username", "rank", "messages", "photos",
            "updated_at"}
    ok = (need <= set(data) and data.get("id") == 4242
          and data.get("full_name") == "سارة" and data.get("username") == "sara_x"
          and data.get("messages") == 250 and data.get("photos") == 4
          and bool(data.get("updated_at")))
    print(f"{'PASS' if ok else 'FAIL'}  ملف JSON للمستخدم: {_uj.path_for(4242)}")
    failures += 0 if ok else 1

    # لو الملفات مش قابلة للكتابة -> الكارت بيشتغل عادي
    import os as _os
    real_dir = _uj.users_dir
    _uj.users_dir = lambda: "/proc/nope/users"   # مستحيل يتكتب فيه
    before = len(sent)
    try:
        await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
        ok = len(sent) > before
    finally:
        _uj.users_dir = real_dir
    print(f"{'PASS' if ok else 'FAIL'}  ملف JSON مش قادر يتكتب -> الكارت شغال")
    failures += 0 if ok else 1
    photo_count["value"] = 1

    # ---------------- المرحلة 9: الأسماء البديلة (اضف امر) ----------------
    print("\n--- اختبار الاسماء البديلة ---")
    import aliasflow as _af

    db.execute("DELETE FROM aliases WHERE chat_id=?", (CHAT_ID,))
    db.execute("DELETE FROM custom_commands WHERE chat_id=?", (CHAT_ID,))
    _af.forget_all()
    _af.TTL = 150.0

    async def feed(text: str, uid: int = OWNER_ID) -> list[str]:
        before = len(sent)
        await dp.feed_update(bot, msg(text, uid=uid))
        return sent[before:]

    # 1) عضو عادي مش إداري: مرفوض
    out = await feed("اضف امر", uid=USER_ID)
    ok = any("للإدارة" in x or "الإدارة" in x for x in out) and _af.state(CHAT_ID, USER_ID)[0] is None
    print(f"{'PASS' if ok else 'FAIL'}  عضو عادي مرفوض من «اضف امر»")
    failures += 0 if ok else 1

    # 2) الخطوة الأولى
    out = await feed("اضف امر")
    ok = any("الامر القديم" in x for x in out) and _af.state(CHAT_ID, OWNER_ID)[0]
    print(f"{'PASS' if ok else 'FAIL'}  «اضف امر» بيسأل على الأمر القديم")
    failures += 0 if ok else 1

    # 3) الخطوة التانية: أمر مش موجود -> مرفوض والحالة فاضلة
    out = await feed("كلامفاضي")
    st = _af.state(CHAT_ID, OWNER_ID)[0]
    ok = any("مش موجود في البوت" in x for x in out) and st and st["step"] == "old"
    print(f"{'PASS' if ok else 'FAIL'}  أمر قديم مش موجود مرفوض")
    failures += 0 if ok else 1

    # 4) أمر موجود -> بيسأل على الأمر الجديد
    out = await feed("ايدي")
    st = _af.state(CHAT_ID, OWNER_ID)[0]
    ok = any("الامر الجديد" in x for x in out) and st and st["step"] == "new"
    print(f"{'PASS' if ok else 'FAIL'}  الأمر القديم اتقبل وسأل على الجديد")
    failures += 0 if ok else 1

    # 5) كلمة موجودة في البوت -> مرفوض
    out = await feed("كتم")
    ok = any("موجود بالفعل" in x for x in out) and db.get_alias(CHAT_ID, "كتم") is None
    print(f"{'PASS' if ok else 'FAIL'}  كلمة موجودة في البوت مرفوضة")
    failures += 0 if ok else 1

    # 6) كلمة فيها مسافة -> مرفوض
    out = await feed("ا ب")
    ok = any("كلمة واحدة" in x for x in out)
    print(f"{'PASS' if ok else 'FAIL'}  كلمة فيها مسافة مرفوضة")
    failures += 0 if ok else 1

    # 7) الحفظ
    out = await feed("ا")
    ok = (any("تم حفظ الامر" in x for x in out)
          and db.get_alias(CHAT_ID, "ا") == "ايدي"
          and _af.state(CHAT_ID, OWNER_ID)[0] is None)
    print(f"{'PASS' if ok else 'FAIL'}  الاسم البديل اتحفظ: {db.get_alias(CHAT_ID, 'ا')}")
    failures += 0 if ok else 1

    # 8) الكلمة الجديدة بتنفذ نفس الأمر القديم بالظبط
    photos_sent.clear()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    cap_old = photos_sent[-1][1] if photos_sent else ""
    photos_sent.clear()
    await dp.feed_update(bot, msg("ا", reply_to=reply_msg, uid=USER_ID))
    cap_new = photos_sent[-1][1] if photos_sent else ""
    ok = bool(cap_old) and cap_old == cap_new
    print(f"{'PASS' if ok else 'FAIL'}  «ا» ردت بنفس كارت «ايدي»")
    failures += 0 if ok else 1

    # 9) الأمر القديم لسه شغال
    photos_sent.clear()
    await dp.feed_update(bot, msg("ايدي", reply_to=reply_msg, uid=USER_ID))
    ok = bool(photos_sent)
    print(f"{'PASS' if ok else 'FAIL'}  الأمر القديم «ايدي» لسه شغال")
    failures += 0 if ok else 1

    # 10) الاسم البديل بيشتغل مع أمر تاني خالص
    await feed("اضف امر")
    await feed("السورس")
    out = await feed("س")
    before = len(sent)
    await dp.feed_update(bot, msg("س", uid=USER_ID))
    alias_reply = sent[before] if len(sent) > before else ""
    before = len(sent)
    await dp.feed_update(bot, msg("السورس", uid=USER_ID))
    real_reply = sent[before] if len(sent) > before else ""
    ok = bool(alias_reply) and alias_reply == real_reply
    print(f"{'PASS' if ok else 'FAIL'}  اسم بديل لأمر تاني (السورس)")
    failures += 0 if ok else 1

    # 11) اسم بديل موجود بالفعل -> مرفوض
    await feed("اضف امر")
    await feed("ايدي")
    out = await feed("ا")
    ok = any("اسم بديل موجود بالفعل" in x for x in out)
    print(f"{'PASS' if ok else 'FAIL'}  اسم بديل مكرر مرفوض")
    failures += 0 if ok else 1

    # 12) الإلغاء
    out = await feed("الغاء")
    ok = any("إلغاء العملية" in x for x in out) and _af.state(CHAT_ID, OWNER_ID)[0] is None
    print(f"{'PASS' if ok else 'FAIL'}  «الغاء» بيلغي العملية")
    failures += 0 if ok else 1

    # 13) انتهاء المدة
    await feed("اضف امر")
    _af.TTL = 0.0
    before = len(sent)
    await dp.feed_update(bot, msg("ايدي", uid=OWNER_ID))
    expired_note = any("انتهت مدة الانتظار" in x for x in sent[before:])
    ok = expired_note and _af.state(CHAT_ID, OWNER_ID)[0] is None
    _af.TTL = 150.0
    print(f"{'PASS' if ok else 'FAIL'}  انتهاء المدة بيلغي الحوار")
    failures += 0 if ok else 1

    # 14) القائمة بتعرض الأسماء البديلة
    out = await feed("الاوامر المضافه")
    ok = any("أسماء بديلة" in x and "ايدي" in x for x in out)
    print(f"{'PASS' if ok else 'FAIL'}  القائمة بتعرض الأسماء البديلة")
    failures += 0 if ok else 1

    # 15) حذف اسم بديل
    out = await feed("حذف امر س")
    ok = any("تم حذف الاسم البديل" in x for x in out) and db.get_alias(CHAT_ID, "س") is None
    print(f"{'PASS' if ok else 'FAIL'}  «حذف امر س» شال الاسم البديل")
    failures += 0 if ok else 1

    # 16) الصيغة القديمة (رد ثابت) لسه شغالة
    out = await feed("اضف امر ززز الرد الثابت")
    ok1 = any("أمر جديد" in x for x in out)
    before = len(sent)
    await dp.feed_update(bot, msg("ززز", uid=USER_ID))
    ok = ok1 and len(sent) > before and "الرد الثابت" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  الصيغة القديمة «اضف امر كلمة رد» لسه شغالة")
    failures += 0 if ok else 1

    # 17) الصيغة القديمة مش بتعمل ظل لأمر موجود
    out = await feed("اضف امر ايدي نص")
    ok = any("أمر موجود بالفعل" in x for x in out) and db.find_command(CHAT_ID, "ايدي") is None
    print(f"{'PASS' if ok else 'FAIL'}  «اضف امر ايدي نص» مرفوض (مش هيشتغل أصلاً)")
    failures += 0 if ok else 1

    # ---------------- المرحلة 9ب: كارت المطور / السورس ----------------
    print("\n--- اختبار كارت المطور ---")
    import devcard as _dc

    _dc.set_username("sw_of")
    _dc.set_name("حودا")
    _dc.set_bio("https://for-me-0.vercel.app/")
    dev_chat["ok"] = True

    words = ["مطور", "المطور", "مطور البوت", "/dev", "مالك", "المالك",
             "سورس", "السورس", "/source", "يا سورس", "سورسي", "تحديث السورس"]
    bad = []
    for w in words:
        photos_sent.clear()
        markups.clear()
        before = len(sent)
        await dp.feed_update(bot, msg(w, uid=USER_ID))
        got_photo = bool(photos_sent) and photos_sent[-1][0] == "DEV_BIG"
        label = markups[-1][0] if markups and markups[-1] else ""
        if not got_photo or label != "المطور حودا":
            bad.append((w, got_photo, label))
    print(f"{'PASS' if not bad else 'FAIL'}  كل أوامر المطور/السورس بترجع كارت: {bad or 'تمام'}")
    failures += 0 if not bad else 1

    # الكابشن فيه الاسم والمعرف والبايو
    photos_sent.clear()
    await dp.feed_update(bot, msg("المطور", uid=USER_ID))
    cap = photos_sent[-1][1] if photos_sent else ""
    checks = {
        "الاسم": "حودا" in cap,
        "الاسم لينك": "t.me/sw_of" in cap,
        "مفيش بايو": "for-me-0.vercel.app" not in cap and "البايو" not in cap,
        "مفيش معرف تحت الصورة": "@sw_of" not in cap.replace("\u200e", ""),
        "مفيش فاصل": "┄" not in cap and "▬" not in cap,
        "سطر واحد": len([ln for ln in cap.split("\n") if ln.strip()]) == 1,
        "عربي": "Bio" not in cap and "UserName" not in cap,
    }
    bad = [k for k, v in checks.items() if not v]
    print(f"{'PASS' if not bad else 'FAIL'}  كابشن المطور: {bad or 'تمام'}")
    failures += 0 if not bad else 1

    # الزرار بيفتح حساب المطور
    ok = bool(markups) and markups[-1] == ["المطور حودا"]
    print(f"{'PASS' if ok else 'FAIL'}  نص الزرار ثابت: المطور حودا")
    failures += 0 if ok else 1

    # الحساب مش موجود -> كارت نص بنفس الزرار
    dev_chat["ok"] = False
    photos_sent.clear()
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("سورسي", uid=USER_ID))
    ok = (not photos_sent and len(sent) > before and "حودا" in sent[-1]
          and markups[-1] == ["المطور حودا"])
    print(f"{'PASS' if ok else 'FAIL'}  صورة الحساب مش متاحة -> كارت نص")
    failures += 0 if ok else 1
    dev_chat["ok"] = True

    # الأدمن بيغيّر البايو
    await dp.feed_update(bot, msg("وضع بايو https://example.com/me", uid=OWNER_ID))
    stored = "https://example.com/me" in _dc.bio()
    photos_sent.clear()
    await dp.feed_update(bot, msg("المطور", uid=USER_ID))
    ok = stored and bool(photos_sent) and "example.com/me" not in photos_sent[-1][1]
    print(f"{'PASS' if ok else 'FAIL'}  البايو بيتخزن ومش بيظهر على الكارت")
    failures += 0 if ok else 1

    # الأدمن بيغيّر الاسم
    await dp.feed_update(bot, msg("وضع اسم المطور حودا ٢", uid=OWNER_ID))
    photos_sent.clear()
    markups.clear()
    await dp.feed_update(bot, msg("المطور", uid=USER_ID))
    ok = (bool(photos_sent) and "حودا ٢" in photos_sent[-1][1]
          and markups[-1] == ["المطور حودا ٢"])
    print(f"{'PASS' if ok else 'FAIL'}  الأدمن غيّر الاسم -> الكابشن والزرار")
    failures += 0 if ok else 1

    # عضو عادي مش قادر يغيّر
    before = len(sent)
    await dp.feed_update(bot, msg("وضع بايو كلام", uid=USER_ID))
    ok = ("للإدارة" in sent[-1] or "الإدارة" in sent[-1]) and "كلام" not in _dc.bio()
    print(f"{'PASS' if ok else 'FAIL'}  عضو عادي مرفوض من تغيير البايو")
    failures += 0 if ok else 1

    # رجّع القيم الافتراضية
    _dc.set_bio(_dc.DEFAULT_BIO)
    _dc.set_name(_dc.DEFAULT_NAME)

    # ---------------- المرحلة 9ج: ردود «بوت» المتقلبة ----------------
    print("\n--- اختبار ردود بوت ---")
    db.execute("DELETE FROM counters WHERE chat_id=? AND name=?", (CHAT_ID, "rotate:bot"))
    lines = ["يارب يكون حاجه مهمه", "عاوز اي دلوقتي مني انت",
             "اسمي حودا يا اعمى", "اتفضل قول عاوز اي دلوقتي"]
    got = []
    for _ in range(4):
        before = len(sent)
        await dp.feed_update(bot, msg("بوت", uid=USER_ID))
        got.append(sent[-1] if len(sent) > before else "")
    ok = got == lines
    print(f"{'PASS' if ok else 'FAIL'}  ٤ ردود بالترتيب: {got == lines}")
    failures += 0 if ok else 1

    before = len(sent)
    await dp.feed_update(bot, msg("بوت", uid=USER_ID))
    ok = len(sent) > before and sent[-1] == lines[0]
    print(f"{'PASS' if ok else 'FAIL'}  الخامس بيرجع للأول: {sent[-1] if len(sent) > before else ''}")
    failures += 0 if ok else 1

    # العدّاد لكل مجموعة لوحده
    other = -1009999999999
    db.activate(other, "مجموعة تانية")
    db.execute("DELETE FROM counters WHERE chat_id=? AND name=?", (other, "rotate:bot"))
    other_msg = Message(
        message_id=70, date=datetime.now(),
        chat=Chat(id=other, type="supergroup", title="مجموعة تانية"),
        from_user=User(id=USER_ID, is_bot=False, first_name="محمود"), text="بوت")
    before = len(sent)
    await dp.feed_update(bot, Update(update_id=70, message=other_msg))
    ok_other = len(sent) > before and sent[-1] == lines[0]
    before = len(sent)
    await dp.feed_update(bot, msg("بوت", uid=USER_ID))
    ok_main = len(sent) > before and sent[-1] == lines[1]   # المجموعة الأولى كملت من مكانها
    ok = ok_other and ok_main
    print(f"{'PASS' if ok else 'FAIL'}  العدّاد لكل مجموعة لوحده")
    failures += 0 if ok else 1

    # تشاكي لسه بردها القديم
    before = len(sent)
    await dp.feed_update(bot, msg("تشاكي", uid=USER_ID))
    ok = len(sent) > before and "بوت الحماية" in sent[-1]
    print(f"{'PASS' if ok else 'FAIL'}  «تشاكي» ردها القديم زي ما هو")
    failures += 0 if ok else 1

    # ---------------- المرحلة 9د: بوابة الاشتراك والترحيب ----------------
    print("\n--- اختبار بوابة الاشتراك ---")
    import onboarding as _ob
    from aiogram.types import ChatMemberUpdated

    def private_msg(text: str, uid: int = USER_ID) -> Update:
        m = Message(message_id=80, date=datetime.now(),
                    chat=Chat(id=uid, type="private"),
                    from_user=User(id=uid, is_bot=False, first_name="محمود"),
                    text=text)
        return Update(update_id=80, message=m)

    def private_call(data: str, uid: int = USER_ID) -> Update:
        m = Message(message_id=81, date=datetime.now(),
                    chat=Chat(id=uid, type="private"),
                    from_user=User(id=uid, is_bot=False, first_name="محمود"),
                    text="")
        cb = CallbackQuery(id="c1", from_user=User(id=uid, is_bot=False,
                                                   first_name="محمود"),
                           chat_instance="1", data=data, message=m)
        return Update(update_id=81, callback_query=cb)

    # قناة السورس في القائمة
    markups.clear()
    markup_links.clear()
    await dp.feed_update(bot, msg("الاوامر", uid=USER_ID))
    links = [url for row in markup_links[-1:] for _, url in row if url]
    ok = "https://t.me/SourceHouda" in links
    print(f"{'PASS' if ok else 'FAIL'}  زرار «قناه السورس» على SourceHouda")
    failures += 0 if ok else 1

    # غير مشترك -> البوابة
    sub_state["value"] = False
    markups.clear()
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/start"))
    gate = sent[-1] if len(sent) > before else ""
    urls = [url for _, url in markup_links[-1]] if markup_links else []
    ok = ("يرجى الاشتراك في قناة السورس" in gate
          and "انا بوت حمايه المجموعات" not in gate
          and "https://t.me/SourceHouda" in urls
          and "تحقق" in (markups[-1] if markups else []))
    print(f"{'PASS' if ok else 'FAIL'}  غير مشترك -> رسالة الاشتراك وزرار اشترك")
    failures += 0 if ok else 1

    # زرار تحقق وهو لسه مش مشترك
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call("sub:check"))
    ok = (len(sent) == before and answers and answers[-1][1]
          and "لسه مش مشترك" in answers[-1][0])
    print(f"{'PASS' if ok else 'FAIL'}  «تحقق» قبل الاشتراك -> تنبيه ومفيش ترحيب")
    failures += 0 if ok else 1

    # اشترك -> الترحيب بالزرارين
    sub_state["value"] = True
    markups.clear()
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/start"))
    welcome = sent[-1] if len(sent) > before else ""
    urls = {t: u for t, u in (markup_links[-1] if markup_links else [])}
    ok = ("مرحبا محمود انا بوت حمايه المجموعات اضفني الى مجموعتك" in welcome
          and urls.get("اضفني لمجموعتك", "").endswith("?startgroup=true")
          and urls.get("مطور السورس") == "https://t.me/sw_of")
    print(f"{'PASS' if ok else 'FAIL'}  مشترك -> الترحيب + زرار الإضافة والمطور")
    failures += 0 if ok else 1

    # زرار تحقق بعد الاشتراك (رسالة البوابة القديمة)
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call("sub:check"))
    ok = (len(sent) > before and "مرحبا محمود" in sent[-1])
    print(f"{'PASS' if ok else 'FAIL'}  «تحقق» بعد الاشتراك -> الترحيب")
    failures += 0 if ok else 1

    # البوت اتضاف لمجموعة -> رسالة ارفعني أدمن
    markups.clear()
    markup_links.clear()
    before = len(sent)
    from aiogram.types import ChatMemberLeft
    joined = ChatMemberUpdated.model_construct(
        chat=Chat(id=CHAT_ID, type="supergroup", title="مجموعة الاختبار"),
        from_user=User(id=USER_ID, is_bot=False, first_name="محمود"),
        date=datetime.now(),
        old_chat_member=ChatMemberLeft.model_construct(
            user=User(id=1, is_bot=True, first_name="GuardBot"), status="left"),
        new_chat_member=ChatMemberMember.model_construct(
            user=User(id=1, is_bot=True, first_name="GuardBot"), status="member"),
    )
    await dp.feed_update(bot, Update(update_id=82, my_chat_member=joined))
    prompt = sent[-1] if len(sent) > before else ""
    ok = ("يرجى رفعي ادمن" in prompt and "تحقق" in (markups[-1] if markups else []))
    print(f"{'PASS' if ok else 'FAIL'}  إضافة البوت للمجموعة -> رسالة ارفعني أدمن")
    failures += 0 if ok else 1

    # زرار تحقق والبوت مش أدمن
    bot_admin["ok"] = False
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call(f"grp:verify:{CHAT_ID}", uid=USER_ID))
    ok = (answers and answers[-1][1] and "أدمن" in answers[-1][0]
          and not any("ارسل امر تفعيل" in x for x in sent[before:]))
    print(f"{'PASS' if ok else 'FAIL'}  البوت مش أدمن -> تحقق مرفوض")
    failures += 0 if ok else 1

    # أدمن بس ناقصه صلاحية
    bot_admin["ok"] = True
    bot_admin["missing"] = ["can_delete_messages"]
    answers.clear()
    await dp.feed_update(bot, private_call(f"grp:verify:{CHAT_ID}", uid=USER_ID))
    ok = answers and answers[-1][1] and "حذف الرسائل" in answers[-1][0]
    print(f"{'PASS' if ok else 'FAIL'}  أدمن ناقص صلاحية -> بيقول الناقص")
    failures += 0 if ok else 1
    bot_admin["missing"] = []

    # أدمن بكل الصلاحيات -> رسالة التفعيل
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call(f"grp:verify:{CHAT_ID}", uid=USER_ID))
    ok = any("ارسل امر تفعيل" in x for x in sent[before:])
    print(f"{'PASS' if ok else 'FAIL'}  أدمن بكل الصلاحيات -> «ارسل امر تفعيل»")
    failures += 0 if ok else 1

    # تفعيل -> رسالة المجموعة + كارت معلومات المجموعة في الخاص
    db.deactivate(CHAT_ID)
    photos_sent.clear()
    photo_chats.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("تفعيل", uid=USER_ID))
    group_msgs = [x for x in sent[before:] if "تم التفعيل" in x]
    group_msg = group_msgs[0] if group_msgs else ""
    card = photos_sent[-1] if photos_sent else ("", "")
    ok = (db.is_active(CHAT_ID) and "تم التفعيل" in group_msg
          and card[0] == "GROUP_BIG" and USER_ID in photo_chats
          and "مجموعة الاختبار" in card[1] and "وصف المجموعة" in card[1]
          and "42" in card[1])
    print(f"{'PASS' if ok else 'FAIL'}  التفعيل -> رسالة + كارت معلومات في الخاص")
    failures += 0 if ok else 1

    # ---------------- المرحلة 11: لوحة تحكم المطور ----------------
    print("\n--- اختبار لوحة المطور ---")
    import devpanel as _dp

    db.activate(CHAT_ID, "مجموعة الاختبار")
    db.save_user(OWNER_ID, "المطور", "owner_x")
    db.save_user(777, "عضو", "")
    db.save_user(888, "سامر", "samer_x")
    db.save_user(4242, "سارة", "sara_x")
    _dp.set_dev_mode(False)
    _dp.clear_pending(OWNER_ID)

    def peer_from(uid: int) -> Message:
        return Message(message_id=9, date=datetime.now(),
                       chat=Chat(id=CHAT_ID, type="supergroup"),
                       from_user=User(id=uid, is_bot=False, first_name=f"عضو{uid}"),
                       text="اهلا")

    def last_since(mark: int) -> str:
        return sent[-1] if len(sent) > mark else ""

    # /admin للمالك: إحصائيات + خمس أزرار
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/admin", uid=OWNER_ID))
    panel = last_since(before)
    buttons = markups[-1] if markups else []
    def _has(word: str) -> bool:
        return any(word in b for b in buttons)

    ok = ("عدد مستخدمين البوت" in panel and "عدد المجموعات" in panel
          and "عدد المحظورين" in panel and "SourceHouda" in panel
          and len(buttons) == 6
          and _has("اذاعه") and _has("المجموعات") and _has("حظر مستخدم")
          and _has("الاشتراك الاجباري")
          and _has("وضع التطوير") and _has("مطورين السورس"))
    print(f"{'PASS' if ok else 'FAIL'}  /admin للمالك -> الإحصائيات والستة أزرار")
    failures += 0 if ok else 1

    # غير المالك: رفض
    before = len(sent)
    await dp.feed_update(bot, private_msg("/admin", uid=USER_ID))
    ok = "لمالك البوت" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  /admin لغير المالك -> رفض")
    failures += 0 if ok else 1

    # أزرار الإذاعة: عاديه/بالتثبيت ثم خاص/مجموعات
    await dp.feed_update(bot, private_call("d:bc", uid=OWNER_ID))
    kinds = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:bc:normal", uid=OWNER_ID))
    auds = markups[-1] if markups else []
    ok = ("اذاعه عاديه" in kinds and "اذاعه بالتثبيت" in kinds
          and any("اذاعه للمستخدمين في الخاص" in b for b in auds)
          and any("اذاعه في المجموعات" in b for b in auds))
    print(f"{'PASS' if ok else 'FAIL'}  الإذاعة -> النوع ثم الوجهة")
    failures += 0 if ok else 1

    # إذاعة للمستخدمين في الخاص + تقرير العدد + مثال الرسالة
    await dp.feed_update(bot, private_call("d:bc:a:normal:private", uid=OWNER_ID))
    copied.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("رسالة الإذاعة", uid=OWNER_ID))
    targets = {to for to, _frm, _mid in copied}
    report = next((x for x in sent[before:] if "وصلت" in x), "")
    ok = ({USER_ID, 777, 888} <= targets and "وصلت" in report
          and "فشلت" in report and copied[-1][0] == OWNER_ID)
    print(f"{'PASS' if ok else 'FAIL'}  إذاعة للخاص -> وصلت للكل والتقرير والمثال")
    failures += 0 if ok else 1

    # إذاعة للمجموعات بالتثبيت
    await dp.feed_update(bot, private_call("d:bc", uid=OWNER_ID))
    await dp.feed_update(bot, private_call("d:bc:pin", uid=OWNER_ID))
    await dp.feed_update(bot, private_call("d:bc:a:pin:groups", uid=OWNER_ID))
    copied.clear()
    pinned.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("إذاعة للمجموعات", uid=OWNER_ID))
    report = next((x for x in sent[before:] if "وصلت" in x), "")
    ok = (any(to == CHAT_ID for to, _f, _m in copied) and CHAT_ID in pinned
          and "بالتثبيت" in report)
    print(f"{'PASS' if ok else 'FAIL'}  إذاعة للمجموعات بالتثبيت -> اتبعتت واتثبتت")
    failures += 0 if ok else 1

    # المجموعات: قايمة أزرار
    markups.clear()
    await dp.feed_update(bot, private_call("d:gr", uid=OWNER_ID))
    ok = any("مجموعة الاختبار" in b for b in (markups[-1] if markups else []))
    print(f"{'PASS' if ok else 'FAIL'}  المجموعات -> قايمة أزرار بأسماء المجموعات")
    failures += 0 if ok else 1

    # معلومات المجموعة: صورة + اسم + ايدي + رابط + أعضاء + زرارين
    markups.clear()
    photos_sent.clear()
    await dp.feed_update(bot, private_call(f"d:gr:{CHAT_ID}", uid=OWNER_ID))
    cap = photos_sent[-1][1] if photos_sent else ""
    buttons = markups[-1] if markups else []
    ok = (bool(photos_sent) and photos_sent[-1][0] == "GROUP_BIG"
          and "مجموعة الاختبار" in cap and str(CHAT_ID) in cap
          and "t.me/+testlink" in cap and "42" in cap
          and any("حظر المجموعة" in b for b in buttons)
          and any("خروج من المجموعة" in b for b in buttons))
    print(f"{'PASS' if ok else 'FAIL'}  معلومات المجموعة -> صورة واسم وايدي ورابط وزرارين")
    failures += 0 if ok else 1

    # حظر المجموعة: البوت مابيردش، وفك الحظر بيرجع
    await dp.feed_update(bot, private_call(f"d:gb:{CHAT_ID}", uid=OWNER_ID))
    banned_group = _dp.group_banned(CHAT_ID)
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    silent = len(sent) == before
    await dp.feed_update(bot, private_call(f"d:gb:{CHAT_ID}", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    ok = banned_group and silent and not _dp.group_banned(CHAT_ID) and len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  حظر المجموعة -> ساكت، وفك الحظر بيرجع يرد")
    failures += 0 if ok else 1

    # حظر مستخدم بالايدي
    markups.clear()
    await dp.feed_update(bot, private_call("d:ban", uid=OWNER_ID))
    ban_buttons = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:ban:new", uid=OWNER_ID))
    banned_in.clear()
    await dp.feed_update(bot, private_msg("777", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=777))
    ok = (any("المستخدمين المحظورين" in b for b in ban_buttons)
          and any("حظر مستخدم" in b for b in ban_buttons)
          and 777 in _dp.banned_users()
          and any(u == 777 for _c, u in banned_in)
          and len(sent) == before)
    print(f"{'PASS' if ok else 'FAIL'}  حظر بالايدي -> اتحظر واتكتم والبوت تجاهله")
    failures += 0 if ok else 1

    # قايمة المحظورين + رفع العقوبة
    markups.clear()
    await dp.feed_update(bot, private_call("d:ban:list", uid=OWNER_ID))
    listed = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:ban:u:777", uid=OWNER_ID))
    detail = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:ban:un:777", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=777))
    ok = (any("777" in b for b in listed)
          and any("رفع العقوبه عنه" in b for b in detail)
          and 777 not in _dp.banned_users() and len(sent) > before)
    print(f"{'PASS' if ok else 'FAIL'}  المحظورين -> قايمة ورفع العقوبة بيرجّعه")
    failures += 0 if ok else 1

    # حظر باليوزر
    await dp.feed_update(bot, private_call("d:ban:new", uid=OWNER_ID))
    await dp.feed_update(bot, private_msg("@samer_x", uid=OWNER_ID))
    ok = 888 in _dp.banned_users()
    print(f"{'PASS' if ok else 'FAIL'}  حظر باليوزر @samer_x -> اتحدد واتحظر")
    failures += 0 if ok else 1
    await dp.feed_update(bot, private_call("d:ban:un:888", uid=OWNER_ID))

    # وضع التطوير
    markups.clear()
    await dp.feed_update(bot, private_call("d:dev", uid=OWNER_ID))
    dev_buttons = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:dev:on", uid=OWNER_ID))
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=USER_ID))
    dev_msg = last_since(before)
    urls = [u for row in markup_links[-1:] for _t, u in row if u]
    before2 = len(sent)
    await dp.feed_update(bot, private_msg("/admin", uid=OWNER_ID))
    owner_ok = "عدد مستخدمين البوت" in last_since(before2)
    await dp.feed_update(bot, private_call("d:dev:off", uid=OWNER_ID))
    before3 = len(sent)
    await dp.feed_update(bot, msg("الاوامر", uid=USER_ID))
    ok = (any("تفعيل وضع التطوير" in b for b in dev_buttons)
          and any("تعطيل وضع التطوير" in b for b in dev_buttons)
          and "وضع التطوير" in dev_msg and "https://t.me/SourceHouda" in urls
          and owner_ok and not _dp.dev_mode() and len(sent) > before3)
    print(f"{'PASS' if ok else 'FAIL'}  وضع التطوير -> بيحجب الناس والمطور لسه شغال")
    failures += 0 if ok else 1

    # مطورين السورس من اللوحة
    markups.clear()
    await dp.feed_update(bot, private_call("d:sdev", uid=OWNER_ID))
    sdev_buttons = markups[-1] if markups else []
    await dp.feed_update(bot, private_call("d:sdev:add", uid=OWNER_ID))
    await dp.feed_update(bot, private_msg("777", uid=OWNER_ID))
    ok = (any("رفع مطور سورس" in b for b in sdev_buttons)
          and any("تنزيل مطور سورس" in b for b in sdev_buttons)
          and 777 in _dp.source_devs())
    print(f"{'PASS' if ok else 'FAIL'}  مطورين السورس -> رفع من اللوحة")
    failures += 0 if ok else 1

    # رفع مطور سورس باليوزر وبالرد + الرد الحرفي
    before = len(sent)
    await dp.feed_update(bot, msg("رفع مطور سورس @samer_x", uid=OWNER_ID))
    by_user = last_since(before)
    before = len(sent)
    await dp.feed_update(bot, msg("رفع مطور سورس", reply_to=peer_from(4242), uid=OWNER_ID))
    by_reply = last_since(before)
    ok = (by_user.strip() == "تم رفعته مطور سورس @samer_x"
          and by_reply.strip() == "تم رفعته مطور سورس @sara_x"
          and 888 in _dp.source_devs() and 4242 in _dp.source_devs())
    print(f"{'PASS' if ok else 'FAIL'}  «رفع مطور سورس» باليوزر وبالرد -> الرد الحرفي")
    failures += 0 if ok else 1

    # قايمة مرقمة
    before = len(sent)
    await dp.feed_update(bot, msg("مطورين السورس", uid=USER_ID))
    listing = last_since(before)
    ok = "1." in listing and "2." in listing and "@samer_x" in listing
    print(f"{'PASS' if ok else 'FAIL'}  «مطورين السورس» -> قايمة مرقمة")
    failures += 0 if ok else 1

    # تنزيل مطور سورس بالأمر
    before = len(sent)
    await dp.feed_update(bot, msg("تنزيل مطور سورس 4242", uid=OWNER_ID))
    ok = ("تم تنزيله من مطورين السورس @sara_x" in last_since(before)
          and 4242 not in _dp.source_devs())
    print(f"{'PASS' if ok else 'FAIL'}  «تنزيل مطور سورس» بالايدي")
    failures += 0 if ok else 1

    # حماية مطور السورس: كتم/حظر/طرد
    before = len(sent)
    await dp.feed_update(bot, msg("كتم", reply_to=peer_from(777), uid=OWNER_ID))
    mute_msg = last_since(before)
    before = len(sent)
    await dp.feed_update(bot, msg("حظر", reply_to=peer_from(777), uid=OWNER_ID))
    ban_msg = last_since(before)
    before = len(sent)
    await dp.feed_update(bot, msg("طرد", reply_to=peer_from(777), uid=OWNER_ID))
    kick_msg = last_since(before)
    ok = ("لا يمكنك كتم مطور السورس" in mute_msg
          and "لا يمكنك حظر مطور السورس" in ban_msg
          and "لا يمكنك طرد مطور السورس" in kick_msg)
    print(f"{'PASS' if ok else 'FAIL'}  حماية مطور السورس -> كتم وحظر وطرد مرفوضين")
    failures += 0 if ok else 1

    # مطور سورس ميقدرش يعاقب مطور سورس
    before = len(sent)
    await dp.feed_update(bot, msg("كتم", reply_to=peer_from(777), uid=888))
    ok = "عفوا لا يمكنك كتم او طرد مستخدم من نفس رتبتك" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  مطور سورس ضد مطور سورس -> مرفوض")
    failures += 0 if ok else 1

    # خروج من المجموعة بتأكيد
    markups.clear()
    await dp.feed_update(bot, private_call(f"d:gl:{CHAT_ID}", uid=OWNER_ID))
    confirm = markups[-1] if markups else []
    left.clear()
    await dp.feed_update(bot, private_call(f"d:glc:{CHAT_ID}", uid=OWNER_ID))
    ok = any("أيوه اخرج" in b for b in confirm) and CHAT_ID in left
    print(f"{'PASS' if ok else 'FAIL'}  خروج من المجموعة -> تأكيد وبعدين خروج")
    failures += 0 if ok else 1
    db.activate(CHAT_ID, "مجموعة الاختبار")
    _dp.remove_source_dev(777)
    _dp.remove_source_dev(888)
    _dp.remove_user_ban(777)
    _dp.remove_user_ban(888)
    _dp.clear_pending(OWNER_ID)

    # ---------------- المرحلة 12: الاشتراك الإجباري ----------------
    print("\n--- اختبار الاشتراك الاجباري ---")
    import forcesub as _fs
    import cache as _cache2

    _fs.clear("groups")
    _fs.clear("bot")
    _cache2.clear()

    def channel_titles() -> list[str]:
        return [i["title"] for i in _fs.load("groups")] + \
               [i["title"] for i in _fs.load("bot")]

    # زرار الاشتراك الاجباري في اللوحة + النوعين
    markups.clear()
    await dp.feed_update(bot, private_call("d:sub", uid=OWNER_ID))
    sub_buttons = markups[-1] if markups else []
    ok = (any("كل المجموعات" in b for b in sub_buttons)
          and any("في البوت" in b for b in sub_buttons))
    print(f"{'PASS' if ok else 'FAIL'}  /admin -> الاشتراك الاجباري -> النوعين")
    failures += 0 if ok else 1

    # تخزين قناة لكل المجموعات باليوزر
    await dp.feed_update(bot, private_call("d:sub:groups", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, private_msg("@SourceHouda", uid=OWNER_ID))
    added = last_since(before)
    ok = (_fs.handles("groups") == ["@SourceHouda"] and "اتضافت" in added
          and "كل المجموعات" in added)
    print(f"{'PASS' if ok else 'FAIL'}  تخزين قناة الاشتراك باليوزر")
    failures += 0 if ok else 1

    # تخزين قناة بالايدي
    await dp.feed_update(bot, private_call("d:sub:groups", uid=OWNER_ID))
    await dp.feed_update(bot, private_msg("-1009999", uid=OWNER_ID))
    ok = _fs.handles("groups") == ["@SourceHouda", "-1009999"]
    print(f"{'PASS' if ok else 'FAIL'}  تخزين قناة الاشتراك بالايدي")
    failures += 0 if ok else 1

    # بوابة المجموعات: مسح الرسالة + تنبيه فيه منشن وزرار القناة
    _fs.clear("groups")
    _fs.add("groups", "@SourceHouda", "قناة السورس", "https://t.me/SourceHouda")
    _cache2.clear()
    sub_state["value"] = False
    deleted.clear()
    markups.clear()
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    warn = last_since(before)
    urls = [u for row in markup_links[-1:] for _t, u in row if u]
    ok = (bool(deleted) and "يجب عليك الاشتراك في قناة السورس اولا" in warn
          and "tg://user?id=555" in warn
          and "https://t.me/SourceHouda" in urls
          and any("قناة السورس" in b for b in (markups[-1] if markups else []))
          and "الاوامر" not in warn)
    print(f"{'PASS' if ok else 'FAIL'}  مجموعة: رسالة غير مشترك بتتمسح ويتنبّه بمنشن")
    failures += 0 if ok else 1

    # لسه مش مشترك -> بيتكرر كل رسالة
    deleted.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    ok = bool(deleted) and "يجب عليك الاشتراك" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  لسه مش مشترك -> التنبيه بيتكرر")
    failures += 0 if ok else 1

    # زرار تحقق في المجموعة لسه مش مشترك
    answers.clear()
    await dp.feed_update(bot, private_call(f"gsub:check:{CHAT_ID}", uid=USER_ID))
    ok = bool(answers) and answers[-1][1] and "لسه مش مشترك" in answers[-1][0]
    print(f"{'PASS' if ok else 'FAIL'}  «تحقق» في المجموعة قبل الاشتراك -> تنبيه")
    failures += 0 if ok else 1

    # اشترك -> الرسايل تعدي عادي
    sub_state["value"] = True
    _fs.forget(USER_ID)
    _cache2.clear()
    deleted.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("الاوامر"))
    ok = not deleted and "الاوامر" not in last_since(before) and len(sent) > before
    print(f"{'PASS' if ok else 'FAIL'}  بعد الاشتراك -> الرسالة عدت والبوت رد")
    failures += 0 if ok else 1

    # بوابة البوت في الخاص: قناة واحدة + تحقق
    _fs.clear("bot")
    _fs.add("bot", "@SourceHouda", "قناة السورس", "https://t.me/SourceHouda")
    _cache2.clear()
    sub_state["value"] = False
    markups.clear()
    markup_links.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/start"))
    gate = last_since(before)
    gate_buttons = markups[-1] if markups else []
    ok = ("يرجى الاشتراك في قناة السورس اولا لاستخدام البوت" in gate
          and any("قناة السورس" in b for b in gate_buttons)
          and gate_buttons[-1] == "تحقق"
          and "انا بوت حمايه المجموعات" not in gate)
    print(f"{'PASS' if ok else 'FAIL'}  بوابة الخاص بقناة واحدة -> رسالة وزرار وتحقق")
    failures += 0 if ok else 1

    # قناتين -> زرارين تحت بعض + تحقق في الآخر
    _fs.add("bot", "-1009999", "مجموعة الاختبار", "https://t.me/+testlink")
    sub_extra["value"] = False
    _cache2.clear()
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, private_msg("/start"))
    gate_buttons = markups[-1] if markups else []
    ok = (len(gate_buttons) == 3 and gate_buttons[-1] == "تحقق"
          and any("قناة السورس" in b for b in gate_buttons)
          and any("مجموعة الاختبار" in b for b in gate_buttons))
    print(f"{'PASS' if ok else 'FAIL'}  بوابة الخاص بقناتين -> زرارين تحت بعض وتحقق")
    failures += 0 if ok else 1

    # تحقق بعد الاشتراك -> ترحيب
    sub_state["value"] = True
    sub_extra["value"] = True
    _fs.forget(USER_ID)
    _cache2.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call("sub:check", uid=USER_ID))
    ok = "انا بوت حمايه المجموعات" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  «تحقق» بعد الاشتراك -> الترحيب")
    failures += 0 if ok else 1

    # أمر المجموعة: اشتراك اجباري + تراجع
    _fs.clear("groups")
    markups.clear()
    before = len(sent)
    await dp.feed_update(bot, msg("اشتراك اجباري", uid=OWNER_ID))
    ask = last_since(before)
    ask_buttons = markups[-1] if markups else []
    ok = ("ارسل قناة الاشتراك الاجباري" in ask
          and any("تراجع" in b for b in ask_buttons))
    print(f"{'PASS' if ok else 'FAIL'}  «اشتراك اجباري» -> يطلب القناة وزرار تراجع")
    failures += 0 if ok else 1

    # تراجع من حد تاني -> الأمر ليس لك
    answers.clear()
    await dp.feed_update(bot, private_call(f"subcancel:{CHAT_ID}:{OWNER_ID}", uid=USER_ID))
    ok = answers and answers[-1][1] and "الامر ليس لك" in answers[-1][0]
    print(f"{'PASS' if ok else 'FAIL'}  «تراجع» من حد تاني -> الامر ليس لك")
    failures += 0 if ok else 1

    # تراجع من صاحب الأمر -> يتلغي
    answers.clear()
    before = len(sent)
    await dp.feed_update(bot, private_call(f"subcancel:{CHAT_ID}:{OWNER_ID}", uid=OWNER_ID))
    ok = "تم التراجع" in last_since(before) and not _fs.handles("groups")
    print(f"{'PASS' if ok else 'FAIL'}  «تراجع» من صاحب الأمر -> اتلغى")
    failures += 0 if ok else 1

    # إضافة القناة بعد الأمر -> «تم اضافة اشتراك اجباري»
    before = len(sent)
    await dp.feed_update(bot, msg("اضف اشتراك اجباري", uid=OWNER_ID))
    asked = "ارسل قناة الاشتراك الاجباري" in last_since(before)
    before = len(sent)
    await dp.feed_update(bot, msg("@SourceHouda", uid=OWNER_ID))
    ok = (asked and last_since(before).strip() == "تم اضافة اشتراك اجباري"
          and _fs.handles("groups") == ["@SourceHouda"])
    print(f"{'PASS' if ok else 'FAIL'}  «اضف اشتراك اجباري» + القناة -> تم الاضافة")
    failures += 0 if ok else 1

    # ازالة الاشتراك الاجباري: الإداري يمسح الكل
    _fs.add("groups", "-1009999", "مجموعة الاختبار", "https://t.me/+testlink")
    before = len(sent)
    await dp.feed_update(bot, msg("ازاله اشتراك اجباري", uid=OWNER_ID))
    cleared = last_since(before)
    ok = (not _fs.handles("groups") and "ازالة الاشتراك الاجباري" in cleared
          and "2" in cleared)
    print(f"{'PASS' if ok else 'FAIL'}  «ازاله اشتراك اجباري» -> مسح الكل وعددهم")
    failures += 0 if ok else 1

    # عضو عادي مينفعش يمسح
    _fs.add("groups", "@SourceHouda", "قناة السورس", "https://t.me/SourceHouda")
    before = len(sent)
    await dp.feed_update(bot, msg("مسح اشتراك اجباري", uid=USER_ID))
    denied = last_since(before)
    ok = bool(_fs.handles("groups")) and "للإدارة بس" in denied
    print(f"{'PASS' if ok else 'FAIL'}  «ازاله اشتراك اجباري» لعضو عادي -> مرفوض")
    failures += 0 if ok else 1
    _fs.clear("groups")

    # مش لاقي القناة
    await dp.feed_update(bot, msg("اشتراك اجباري", uid=OWNER_ID))
    before = len(sent)
    await dp.feed_update(bot, msg("@nope_channel", uid=OWNER_ID))
    ok = "مش لاقي القناة" in last_since(before)
    print(f"{'PASS' if ok else 'FAIL'}  قناة مش موجودة -> رسالة واضحة")
    failures += 0 if ok else 1

    # تنظيف
    _fs.clear("groups")
    _fs.clear("bot")
    _cache2.clear()
    sub_state["value"] = True
    sub_extra["value"] = True
    db.activate(CHAT_ID, "مجموعة الاختبار")

    # ---------------- المرحلة 13: زرار الرجوع في كل شاشة ----------------
    print("\n--- اختبار زرار الرجوع في كل شاشة ---")
    db.save_user(777, "عضو", "")
    if 777 not in _dp.banned_users():
        _dp.add_user_ban(777)
    if 777 not in _dp.source_devs():
        _dp.add_source_dev(777)

    async def open_screen(data: str):
        markups.clear()
        markup_data.clear()
        before = len(sent)
        await dp.feed_update(bot, private_call(data, uid=OWNER_ID))
        labels = markups[-1] if markups else []
        datas = markup_data[-1] if markup_data else []
        return labels, datas, last_since(before)

    def back_target(labels: list[str], datas: list[str]) -> str | None:
        for label, data in zip(labels, datas):
            if "رجوع" in label:
                return data
        return None

    # (الشاشة, بياناتها, علامة الشاشة الأب)
    screens = [
        ("اذاعه", "d:bc", "لوحة تحكم المطور"),
        ("نوع الإذاعة", "d:bc:normal", "اختار نوع الإذاعة"),
        ("وجهة الإذاعة", "d:bc:a:normal:private", "اختار نوع الإذاعة"),
        ("المجموعات", "d:gr", "لوحة تحكم المطور"),
        ("معلومات مجموعة", f"d:gr:{CHAT_ID}", "اختار مجموعة"),
        ("تأكيد الخروج", f"d:gl:{CHAT_ID}", "مجموعة الاختبار"),
        ("حظر مستخدم", "d:ban", "لوحة تحكم المطور"),
        ("قايمة المحظورين", "d:ban:list", "حظر مستخدم"),
        ("حظر مستخدم (طلب الايدي)", "d:ban:new", "حظر مستخدم"),
        ("مستخدم محظور", "d:ban:u:777", "المحظورين"),
        ("وضع التطوير", "d:dev", "لوحة تحكم المطور"),
        ("مطورين السورس", "d:sdev", "لوحة تحكم المطور"),
        ("رفع مطور سورس (طلب اليوزر)", "d:sdev:add", "مطورين السورس"),
        ("تنزيل مطور سورس (القايمة)", "d:sdev:del", "مطورين السورس"),
        ("الاشتراك الاجباري", "d:sub", "لوحة تحكم المطور"),
        ("الاشتراك الاجباري (النوع)", "d:sub:groups", "الاشتراك الاجباري"),
    ]

    dead = []
    for name, data, parent_mark in screens:
        labels, datas, _text = await open_screen(data)
        target = back_target(labels, datas)
        if target is None:
            dead.append((name, "مفيش زرار رجوع"))
            continue
        _labels2, _datas2, parent_text = await open_screen(target)
        if parent_mark not in parent_text:
            dead.append((name, f"الرجوع راح لـ {target} ومجابش «{parent_mark}»"))

    ok = not dead
    print(f"{'PASS' if ok else 'FAIL'}  كل شاشة فيها زرار رجوع بيرجع مستوى واحد "
          f"({len(screens)} شاشة){'' if ok else ' — ' + str(dead[:3])}")
    failures += 0 if ok else 1

    # الرجوع من قسم بيرجع للوحة نفسها
    labels, datas, _t = await open_screen("d:sub")
    target = back_target(labels, datas)
    _l, _d, home_text = await open_screen(target)
    ok = "لوحة تحكم المطور" in home_text and "مطورين السورس" in home_text
    print(f"{'PASS' if ok else 'FAIL'}  «رجوع» من قسم بيرجع للوحة /admin")
    failures += 0 if ok else 1

    # تنظيف
    _dp.clear_pending(OWNER_ID)
    _dp.remove_user_ban(777)
    _dp.remove_source_dev(777)

    # ---------------- المرحلة 10: التخزين (Postgres / SQLite) ----------------
    print("\n--- اختبار التخزين ---")

    # كل استعلامات البوت صالحة لـ Postgres (بدون سيرفر: تحليل نحوي)
    uniq = sorted(set(recorder.sqls))
    ok = len(uniq) > 40
    print(f"{'PASS' if ok else 'FAIL'}  استعلامات اتسجلت من التشغيل الفعلي: {len(uniq)}")
    failures += 0 if ok else 1

    try:
        import pglast

        bad = []
        for sql in uniq:
            try:
                # %s مكان الباراميتر، بنحط NULL عشان نحلل الصيغة نفسها
                pglast.parse_sql(db.to_pg(sql).replace("%s", "NULL"))
            except Exception as exc:  # noqa: BLE001
                bad.append((sql[:70], str(exc)[:60]))
        ok = not bad
        print(f"{'PASS' if ok else 'FAIL'}  كل الاستعلامات تنفع Postgres: {bad[:2] if bad else 'تمام'}")
    except ImportError:
        ok = "?" not in db.to_pg(uniq[0]) if uniq else False
        print(f"{'PASS' if ok else 'FAIL'}  تحويل الاستعلامات لـ %s (pglast مش متسطبة)")
    failures += 0 if ok else 1

    # بنية الجداول: نفس الجداول بالظبط في النسختين
    import re as _re

    def tables(sql: str) -> set:
        return set(_re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", sql))

    pg = db.pg_schema()
    ok = (tables(pg) == tables(db.SCHEMA) and "users_json" in tables(pg)
          and "AUTOINCREMENT" not in pg and "datetime(" not in pg
          and "?" not in pg and "BIGSERIAL PRIMARY KEY" in pg
          and len(tables(pg)) == 13)
    print(f"{'PASS' if ok else 'FAIL'}  نفس الـ13 جدول في Postgres: {sorted(tables(pg))[:4]}…")
    failures += 0 if ok else 1

    try:
        import pglast as _pg

        ok = len(_pg.parse_sql(pg)) >= 13
        print(f"{'PASS' if ok else 'FAIL'}  DDL بتاع Postgres بيتحلل صح")
    except ImportError:
        ok = pg.count("CREATE TABLE IF NOT EXISTS") == 13
        print(f"{'PASS' if ok else 'FAIL'}  DDL بتاع Postgres (13 جدول)")
    failures += 0 if ok else 1

    # مرآة JSON في الداتابيز
    db.save_user_json(4242, '{"id": 4242}')
    ok = db.load_user_json(4242) == '{"id": 4242}'
    print(f"{'PASS' if ok else 'FAIL'}  جدول users_json بيخزن ويرجع")
    failures += 0 if ok else 1

    real_is_pg = db.is_postgres
    db.is_postgres = lambda: True
    try:
        _uj.write(4242, {"id": 4242, "photos": 4, "updated_at": "x"})
        stored = db.load_user_json(4242) or ""
        ok = "\"photos\": 4" in stored
    finally:
        db.is_postgres = real_is_pg
    print(f"{'PASS' if ok else 'FAIL'}  ملف JSON بيتكتب في الداتابيز لو Postgres")
    failures += 0 if ok else 1

    # DATABASE_URL غلط -> البوت بيقف بخطأ واضح، مش بيكمل بملفات محلية
    from config import cfg as _cfg
    real_url = _cfg.database_url
    _cfg.database_url = "postgresql://u:p@127.0.0.1:1/none"
    try:
        try:
            db._make_backend()
            ok = False
        except RuntimeError as exc:
            ok = "DATABASE_URL" in str(exc)
    finally:
        _cfg.database_url = real_url
    print(f"{'PASS' if ok else 'FAIL'}  DATABASE_URL غلط -> وقف بخطأ واضح")
    failures += 0 if ok else 1

    # تشغيل حقيقي: DATABASE_URL غلط -> العملية بتخرج بكود خطأ
    import subprocess
    root = os.path.dirname(os.path.abspath(__file__))
    env = dict(os.environ)
    env.update({"TOKEN": "123456:TEST",
                "DATABASE_URL": "postgresql://u:p@127.0.0.1:1/none"})
    env.pop("DB_PATH", None)
    proc = subprocess.run([sys.executable, "main.py"], cwd=root, env=env,
                          capture_output=True, text=True, timeout=90)
    out = (proc.stdout or "") + (proc.stderr or "")
    ok = proc.returncode == 2 and "DATABASE_URL" in out
    print(f"{'PASS' if ok else 'FAIL'}  البوت بيقف بكود {proc.returncode} لو القاعدة مش متاحة")
    failures += 0 if ok else 1

    # التوكن من أول main.py لو المتغيرات مش متظبطة
    import config as _cfgmod
    import main as _mainmod

    saved_token = os.environ.pop("TOKEN", None)
    saved_admin = os.environ.pop("ADMIN_ID", None)
    old_values = (_mainmod.BOT_TOKEN, _mainmod.OWNER_ID)
    try:
        _mainmod.BOT_TOKEN = "111:FROM_MAIN"
        _mainmod.OWNER_ID = 424242
        c = _cfgmod.Config.load()
        ok = c.token == "111:FROM_MAIN" and c.admins == [424242]
    finally:
        _mainmod.BOT_TOKEN, _mainmod.OWNER_ID = old_values
        if saved_token is not None:
            os.environ["TOKEN"] = saved_token
        if saved_admin is not None:
            os.environ["ADMIN_ID"] = saved_admin
    print(f"{'PASS' if ok else 'FAIL'}  BOT_TOKEN/OWNER_ID من أول main.py لما المتغيرات فاضية")
    failures += 0 if ok else 1

    # من غير توكن خالص -> رسالة عربية واضحة وخروج بكود 1
    env2 = dict(os.environ)
    for key in ("TOKEN", "BOT_TOKEN", "ADMIN_ID", "DATABASE_URL"):
        env2.pop(key, None)
    proc = subprocess.run([sys.executable, "main.py"], cwd=root, env=env2,
                          capture_output=True, text=True, timeout=90)
    out = (proc.stdout or "") + (proc.stderr or "")
    ok = (proc.returncode == 1 and "BOT_TOKEN" in out and "main.py" in out
          and "مفيش توكن" in out)
    print(f"{'PASS' if ok else 'FAIL'}  من غير توكن -> رسالة عربي تقول حط التوكن في main.py")
    failures += 0 if ok else 1

    # من غير DATABASE_URL -> SQLite زي الأول
    ok = real_url == "" and db.backend().name == "sqlite"
    print(f"{'PASS' if ok else 'FAIL'}  من غير DATABASE_URL -> SQLite")
    failures += 0 if ok else 1

    total = STATS['checks']
    await bot.session.close()
    print(f"\nنتيجة: {total - failures}/{total} نجحت")
    return failures


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(run()) else 0)
