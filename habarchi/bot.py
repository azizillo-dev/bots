"""Habarchi: kanalga post chiqishi bilan birinchi bo'lib comment yozadigan userbot (Telethon).

Commentlar sizning akkauntingizdan yoziladi (userbot). Boshqaruv esa oddiy bot orqali:
/start bosasiz va tugmalar bilan kanal tanlaysiz, commentni belgilaysiz, yoqib-o'chirasiz.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path

from telethon import Button, TelegramClient, errors, events, functions, types

BASE = Path(__file__).resolve().parent
STATE_FILE = BASE / "state.json"
LOG = logging.getLogger("habarchi")
PAGE = 8  # kanal ro'yxatida bir sahifadagi tugmalar soni

HELP = (
    "Buyruqlar (Saved Messages ichida yoziladi, bot menyusiga muqobil):\n"
    ".kanal — commentlari yoqilgan kanal va guruhlaringiz ro'yxati\n"
    ".kanal so'z — nomida shu so'z borlarini qidirish\n"
    ".kanal N — oxirgi ro'yxatdagi N-raqamlisini tanlash\n"
    ".set — biror xabarga reply qilib yozing: o'sha xabar comment bo'ladi (rasm/video ham)\n"
    ".set matn — comment shu matn bo'ladi\n"
    ".on / .off — yoqish / o'chirish\n"
    ".test — commentni shu yerga namuna qilib yuboradi\n"
    ".status — holat"
)


def load_env(path: Path = BASE / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class State:
    """Tanlangan kanal, comment manbai va yoqilgan/o'chirilganligi; state.json da saqlanadi."""

    def __init__(self, path: Path):
        self.path = path
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.enabled: bool = data.get("enabled", True)
        self.text: str | None = data.get("text")
        self.saved_msg_id: int | None = data.get("saved_msg_id")
        self.saved_peer: int | None = data.get("saved_peer")  # None = Saved Messages, aks holda bot chati
        self.channel_id: int | None = data.get("channel_id")

    def save(self) -> None:
        data = {"enabled": self.enabled, "text": self.text, "saved_msg_id": self.saved_msg_id,
                "saved_peer": self.saved_peer, "channel_id": self.channel_id}
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class Habarchi:
    def __init__(self, client: TelegramClient, state: State, retry_window: float = 5.0):
        self.client = client  # sizning akkauntingiz
        self.bot: TelegramClient | None = None  # boshqaruv boti (ixtiyoriy)
        self.bot_id = 0
        self.state = state
        self.retry_window = retry_window  # guruhdagi forward paydo bo'lishini necha soniya kutish
        self.me_id = 0
        self.channel: types.Channel | None = None
        self.group: types.Channel | None = None
        self.comment_msg: types.Message | None = None  # belgilangan comment xabari
        self.choices: list[types.Channel] = []  # oxirgi ko'rsatilgan kanal ro'yxati
        self.awaiting: str | None = None  # bot menyusida kutilayotgan narsa: "comment" yoki "search"
        self.done: set[object] = set()  # comment yozilgan postlar (post id yoki ("album", grouped_id))

    # ---------- kanal tanlash ----------

    async def list_chats(self, query: str = "") -> list[types.Channel]:
        """Akkaunt a'zo bo'lgan, commentlari yoqilgan kanal va guruhlar (ixtiyoriy nom bo'yicha qidiruv)."""
        query = query.casefold()
        return [d.entity async for d in self.client.iter_dialogs()
                if isinstance(d.entity, types.Channel) and not d.entity.left and d.entity.has_link
                and query in d.entity.title.casefold()]

    @staticmethod
    def chats_text(chats: list[types.Channel]) -> str:
        return "\n".join(f"{i}. {'📢' if c.broadcast else '👥'} {c.title}" for i, c in enumerate(chats, 1))

    async def select(self, chat: types.Channel) -> str | None:
        """Kanal yoki uning comment guruhini tanlaydi. Xato bo'lsa sababini qaytaradi."""
        full = await self.client(functions.channels.GetFullChannelRequest(chat))
        linked = full.full_chat.linked_chat_id
        if not linked:
            return f"«{chat.title}» da commentlar yoqilmagan (kanal bilan guruh ulanmagan)."
        other = next(c for c in full.chats if c.id == linked)
        channel, group = (chat, other) if chat.broadcast else (other, chat)
        for entity, name in ((channel, "kanal"), (group, "comment guruhi")):
            if getattr(entity, "left", False):
                try:
                    await self.client(functions.channels.JoinChannelRequest(entity))
                    LOG.info("%s ga qo'shildi: %s", name, entity.title)
                except errors.RPCError as exc:
                    LOG.warning("%s ga qo'shilib bo'lmadi (%s)", name, exc)
        self.channel, self.group = channel, group
        self.state.channel_id = channel.id
        self.state.save()
        LOG.info("Tanlandi — kanal: %s | guruh: %s", channel.title, group.title)
        return None

    async def setup(self, channel_ref: str) -> None:
        if channel_ref:
            ref: object = int(channel_ref) if channel_ref.lstrip("-").isdigit() else channel_ref
            if isinstance(ref, int):
                await self.client.get_dialogs()  # raqamli id ni topish uchun keshni to'ldiradi
            error = await self.select(await self.client.get_entity(ref))
            if error:
                sys.exit(error)
        elif self.state.channel_id:
            chat = next((c for c in await self.list_chats() if c.id == self.state.channel_id), None)
            if chat is None or await self.select(chat):
                LOG.warning("Oldin tanlangan kanal topilmadi — qaytadan tanlang")
        await self.load_comment()
        LOG.info("Kanal: %s | comment: %s | holat: %s", self.channel.title if self.channel else "TANLANMAGAN",
                 self.describe(), "ON" if self.state.enabled else "OFF")

    def choices_text(self) -> str:
        if not self.choices:
            return "Commentlari yoqilgan kanal yoki guruh topilmadi."
        return ("📢 kanal, 👥 guruh:\n" + self.chats_text(self.choices)
                + "\n\nTanlash uchun: .kanal N  (masalan .kanal 1)")

    async def send_long(self, chat, text: str, reply_to: int | None = None) -> None:
        """Telegram 4096 belgidan uzun xabarni qabul qilmaydi — qatorlar bo'yicha bo'lib yuboradi."""
        chunk = ""
        for line in text.split("\n"):
            if len(chunk) + len(line) + 1 > 4000:
                await self.client.send_message(chat, chunk, reply_to=reply_to)
                chunk = ""
            chunk += line + "\n"
        if chunk.strip():
            await self.client.send_message(chat, chunk, reply_to=reply_to)

    # ---------- comment manbai ----------

    async def load_comment(self) -> None:
        self.comment_msg = None
        if self.state.saved_msg_id:
            peer = types.PeerUser(self.state.saved_peer) if self.state.saved_peer else "me"
            try:
                self.comment_msg = await self.client.get_messages(peer, ids=self.state.saved_msg_id)
            except (ValueError, errors.RPCError) as exc:
                LOG.warning("Belgilangan xabarni o'qib bo'lmadi: %s", exc)
            if self.comment_msg is None:
                LOG.warning("Belgilangan comment xabari topilmadi (o'chirilgan bo'lishi mumkin)")

    def describe(self) -> str:
        if self.comment_msg is not None:
            kind = "media + matn" if self.comment_msg.media else "matn"
            return f"({kind}) {self.comment_msg.raw_text[:60]!r}"
        if self.state.text:
            return repr(self.state.text[:60])
        return "belgilanmagan"

    def payload(self) -> types.Message | str | None:
        return self.comment_msg if self.comment_msg is not None else self.state.text

    async def set_comment(self, msg: types.Message | None, text: str | None, peer: int | None) -> None:
        self.state.saved_msg_id = msg.id if msg else None
        self.state.saved_peer = peer if msg else None
        self.state.text = None if msg else text
        self.state.save()
        await self.load_comment()
        LOG.info("Yangi comment: %s", self.describe())

    # ---------- asosiy ish ----------

    async def on_message(self, event: events.NewMessage.Event) -> None:
        msg = event.message
        cid = getattr(msg.peer_id, "channel_id", None)
        if cid is None:
            if not msg.out:
                return
            if event.chat_id == self.me_id and msg.raw_text.startswith("."):
                await self.on_command(event)
            elif self.bot_id and event.chat_id == self.bot_id and self.awaiting == "comment" \
                    and not msg.raw_text.startswith("/"):
                await self.on_comment_sent_to_bot(msg)
        elif self.group is not None and cid == self.group.id:
            if not msg.out:
                await self.on_group_message(event)
        elif self.channel is not None and cid == self.channel.id:
            await self.on_channel_post(event)

    def claim(self, post_id: int, grouped_id: int | None) -> bool:
        """Post uchun comment hali yozilmagan bo'lsa band qiladi. await siz — poyga bo'lmaydi."""
        key = ("album", grouped_id) if grouped_id else post_id
        if key in self.done:
            return False
        self.done.add(key)
        if len(self.done) > 5000:
            self.done.clear()
            self.done.add(key)
        return True

    async def on_group_message(self, event: events.NewMessage.Event) -> None:
        """Guruhga avtomatik forward signali kelsa (katta guruhlarda Telegram ko'pincha yubormaydi)."""
        msg = event.message
        fwd = msg.fwd_from
        if not (fwd and isinstance(fwd.saved_from_peer, types.PeerChannel)
                and fwd.saved_from_peer.channel_id == self.channel.id):
            return
        if not self.state.enabled or not self.payload():
            return
        if not self.claim(fwd.saved_from_msg_id, msg.grouped_id):
            return
        await self.send(self.group, msg.id, fwd.saved_from_msg_id, fwd.date.timestamp(), "guruh", time.time())

    async def on_channel_post(self, event: events.NewMessage.Event) -> None:
        """Asosiy yo'l: kanal posti kelishi bilan guruhdagi forward'ni so'rab olib, darhol unga javob yozadi."""
        got = time.time()
        msg = event.message
        if not self.state.enabled or not self.payload():
            return
        key = ("album", msg.grouped_id) if msg.grouped_id else msg.id
        channel, group = self.channel, self.group
        deadline = got + self.retry_window
        last_error: Exception | None = None
        while time.time() < deadline:
            if key in self.done or channel is not self.channel:
                return  # boshqa yo'l allaqachon yozdi yoki kanal almashtirildi
            try:
                r = await self.client(functions.messages.GetDiscussionMessageRequest(peer=channel, msg_id=msg.id))
                roots = [m for m in r.messages if getattr(m.peer_id, "channel_id", None) == group.id]
                if roots:
                    root = min(roots, key=lambda m: m.id).id
                    if self.claim(msg.id, msg.grouped_id):
                        await self.send(group, root, msg.id, msg.date.timestamp(), "kanal", got)
                    return
            except errors.FloodWaitError as exc:
                LOG.error("Telegram cheklovi: %s soniya kutish kerak", exc.seconds)
                return
            except errors.RPCError as exc:  # forward hali tayyor emas — qayta urinamiz
                last_error = exc
            await asyncio.sleep(0.05)
        LOG.error("Post #%s: guruhdagi forward %.0f s ichida topilmadi (%s)", msg.id, self.retry_window, last_error)

    async def send(self, group, reply_to: int, post_id: int, posted_at: float, path: str, got: float) -> None:
        start = time.time()
        try:
            await self.client.send_message(group, self.payload(), reply_to=reply_to)
        except errors.FloodWaitError as exc:
            LOG.error("Telegram cheklovi: %s soniya kutish kerak", exc.seconds)
            return
        except errors.RPCError as exc:
            LOG.error("Comment yozilmadi (post #%s): %s", post_id, exc)
            return
        done = time.time()
        LOG.info("Post #%s ga comment yozildi [%s]: signal +%.2f s, qidiruv %d ms, yuborish %d ms, jami ~%.2f s",
                 post_id, path, got - posted_at, (start - got) * 1000, (done - start) * 1000, done - posted_at)

    # ---------- boshqaruv boti (/start, tugmalar) ----------

    def menu(self) -> tuple[str, list]:
        text = ("🤖 Habarchi\n\n"
                f"📢 Kanal: {self.channel.title if self.channel else 'tanlanmagan'}\n"
                f"✍️ Comment: {self.describe()}\n"
                f"⚙️ Holat: {'✅ yoqilgan' if self.state.enabled else '⏸ o‘chirilgan'}")
        buttons = [
            [Button.inline("📢 Kanal tanlash", b"chs:0"), Button.inline("✍️ Comment belgilash", b"setc")],
            [Button.inline("⏸ O'chirish" if self.state.enabled else "▶️ Yoqish", b"tog"),
             Button.inline("🧪 Test", b"test")],
        ]
        return text, buttons

    def chats_page(self, page: int) -> tuple[str, list]:
        if not self.choices:
            return ("Commentlari yoqilgan kanal yoki guruh topilmadi.",
                    [[Button.inline("🔎 Qidirish", b"srch"), Button.inline("⬅️ Menyu", b"menu")]])
        pages = (len(self.choices) - 1) // PAGE + 1
        page = max(0, min(page, pages - 1))
        rows = [[Button.inline(f"{'📢' if c.broadcast else '👥'} {c.title[:45]}", f"ch:{i}".encode())]
                for i, c in enumerate(self.choices[page * PAGE:(page + 1) * PAGE], page * PAGE)]
        nav = []
        if page > 0:
            nav.append(Button.inline("◀️", f"pg:{page - 1}".encode()))
        nav.append(Button.inline(f"{page + 1}/{pages}", b"noop"))
        if page < pages - 1:
            nav.append(Button.inline("▶️", f"pg:{page + 1}".encode()))
        rows += [nav, [Button.inline("🔎 Qidirish", b"srch"), Button.inline("⬅️ Menyu", b"menu")]]
        return f"Comment yoziladigan kanalni tanlang ({len(self.choices)} ta):", rows

    async def on_bot_message(self, event: events.NewMessage.Event) -> None:
        if event.sender_id != self.me_id:
            await event.reply("Bu shaxsiy bot.")
            return
        text = event.raw_text.strip()
        if text.startswith("/"):
            self.awaiting = None
            menu_text, buttons = self.menu()
            await event.respond(menu_text, buttons=buttons)
        elif self.awaiting == "search":
            self.awaiting = None
            self.choices = await self.list_chats(text)
            label, buttons = self.chats_page(0)
            await event.respond(f"🔎 «{text}» bo'yicha. " + label, buttons=buttons)
        # awaiting == "comment" bo'lsa xabarni userbot tomoni (on_comment_sent_to_bot) ushlaydi

    async def on_comment_sent_to_bot(self, msg: types.Message) -> None:
        self.awaiting = None
        await self.set_comment(msg, None, self.bot_id)
        text, buttons = self.menu()
        await self.bot.send_message(self.me_id, "✅ Comment saqlandi. Shu xabarni o'chirmang.\n\n" + text,
                                    buttons=buttons)

    async def on_bot_callback(self, event: events.CallbackQuery.Event) -> None:
        if event.sender_id != self.me_id:
            await event.answer("Bu shaxsiy bot.", alert=True)
            return
        data = event.data.decode()
        if data == "menu":
            self.awaiting = None
            text, buttons = self.menu()
            await event.edit(text, buttons=buttons)
        elif data.startswith(("chs:", "pg:")):
            if data.startswith("chs:"):
                await event.answer("Yuklanmoqda...")
                self.choices = await self.list_chats()
            text, buttons = self.chats_page(int(data.split(":")[1]))
            await event.edit(text, buttons=buttons)
        elif data.startswith("ch:"):
            idx = int(data[3:])
            if idx >= len(self.choices):
                await event.answer("Ro'yxat eskirgan, qaytadan oching.", alert=True)
                return
            error = await self.select(self.choices[idx])
            if error:
                await event.answer(error, alert=True)
                return
            await event.answer(f"✅ Tanlandi: {self.channel.title}")
            text, buttons = self.menu()
            await event.edit(text, buttons=buttons)
        elif data == "srch":
            self.awaiting = "search"
            await event.edit("🔎 Kanal yoki guruh nomidan bir so'z yozing:",
                             buttons=[[Button.inline("⬅️ Bekor qilish", b"menu")]])
        elif data == "setc":
            self.awaiting = "comment"
            await event.edit("✍️ Comment bo'ladigan xabarni shu yerga yuboring.\n"
                             "Matn, rasm, video, stiker yoki forward bo'lishi mumkin.",
                             buttons=[[Button.inline("⬅️ Bekor qilish", b"menu")]])
        elif data == "tog":
            self.state.enabled = not self.state.enabled
            self.state.save()
            text, buttons = self.menu()
            await event.edit(text, buttons=buttons)
        elif data == "test":
            if not self.payload():
                await event.answer("Avval commentni belgilang.", alert=True)
                return
            await self.client.send_message("me", self.payload())
            await event.answer("Namuna Saved Messages ga yuborildi.", alert=True)
        else:
            await event.answer()

    # ---------- Saved Messages buyruqlari ----------

    async def on_command(self, event: events.NewMessage.Event) -> None:
        cmd, _, arg = event.raw_text.partition(" ")
        cmd, arg = cmd.lower(), arg.strip()
        if cmd == ".kanal":
            if arg.isdigit() and self.choices and 1 <= int(arg) <= len(self.choices):
                error = await self.select(self.choices[int(arg) - 1])
                await event.reply("❌ " + error if error else
                                  f"✅ Kanal: {self.channel.title}\nGuruh: {self.group.title}")
            elif arg.isdigit():
                await event.reply("Avval .kanal yoki .kanal so'z bilan ro'yxat oling, keyin raqamni yozing.")
            else:
                self.choices = await self.list_chats(arg)
                await self.send_long("me", self.choices_text(), reply_to=event.id)
        elif cmd == ".set":
            reply = await event.get_reply_message()
            if reply is None and not arg:
                await event.reply(HELP)
                return
            await self.set_comment(reply, arg, None)
            await event.reply(f"✅ Comment saqlandi: {self.describe()}")
        elif cmd in (".on", ".off"):
            self.state.enabled = cmd == ".on"
            self.state.save()
            await event.reply("✅ Yoqildi" if self.state.enabled else "⏸ O'chirildi")
        elif cmd == ".test":
            if self.payload():
                await self.client.send_message("me", self.payload())
            else:
                await event.reply("Comment belgilanmagan. " + HELP)
        elif cmd == ".status":
            title = self.channel.title if self.channel else "tanlanmagan (.kanal)"
            await event.reply(f"Kanal: {title}\nHolat: {'ON' if self.state.enabled else 'OFF'}\n"
                              f"Comment: {self.describe()}\n\n{HELP}")


async def main() -> None:
    load_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("telethon").setLevel(logging.WARNING)
    logging.getLogger("telethon.client.users").setLevel(logging.INFO)  # flood wait uxlashlari ko'rinsin
    try:
        api_id, api_hash = int(os.environ["API_ID"]), os.environ["API_HASH"]
    except (KeyError, ValueError):
        sys.exit(".env faylida API_ID va API_HASH to'ldirilishi kerak (.env.example ga qarang)")

    state = State(STATE_FILE)
    if state.text is None and state.saved_msg_id is None and os.environ.get("COMMENT_TEXT"):
        state.text = os.environ["COMMENT_TEXT"]

    session = os.environ.get("SESSION", "habarchi")
    client = TelegramClient(str(BASE / session), api_id, api_hash)
    await client.start()  # birinchi marta: telefon raqam, kod va (bo'lsa) 2FA parol so'raydi
    me = await client.get_me()
    LOG.info("Akkaunt: %s (@%s)", me.first_name, me.username)

    bot = Habarchi(client, state, float(os.environ.get("RETRY_WINDOW", "5")))
    bot.me_id = me.id

    token = os.environ.get("BOT_TOKEN", "").strip()
    if token:
        bot.bot = TelegramClient(str(BASE / f"{session}_bot"), api_id, api_hash)
        await bot.bot.start(bot_token=token)
        bot_me = await bot.bot.get_me()
        bot.bot_id = bot_me.id
        await client.get_input_entity(bot_me.username)  # bot chati userbot keshida bo'lsin
        bot.bot.add_event_handler(bot.on_bot_message, events.NewMessage(incoming=True, func=lambda e: e.is_private))
        bot.bot.add_event_handler(bot.on_bot_callback, events.CallbackQuery())
        LOG.info("Boshqaruv boti: @%s — /start bosing", bot_me.username)

    await bot.setup(os.environ.get("CHANNEL", "").strip())
    client.add_event_handler(bot.on_message, events.NewMessage())

    if bot.bot is not None:
        try:
            text, buttons = bot.menu()
            await bot.bot.send_message(me.id, "Bot ishga tushdi.\n\n" + text, buttons=buttons)
        except (ValueError, errors.RPCError):
            LOG.info("Botga hali /start bosilmagan — menyu yuborilmadi")

    LOG.info("Ishga tushdi. Yangi postlar kutilmoqda...")
    waits = [client.run_until_disconnected()]
    if bot.bot is not None:
        waits.append(bot.bot.run_until_disconnected())
    await asyncio.gather(*waits)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
