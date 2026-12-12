"""Habarchi: kanalga post chiqishi bilan birinchi bo'lib comment yozadigan userbot (Telethon)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path

from telethon import TelegramClient, errors, events, functions, types

BASE = Path(__file__).resolve().parent
STATE_FILE = BASE / "state.json"
LOG = logging.getLogger("habarchi")

HELP = (
    "Buyruqlar (Saved Messages ichida yoziladi):\n"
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
        self.channel_id: int | None = data.get("channel_id")

    def save(self) -> None:
        data = {"enabled": self.enabled, "text": self.text, "saved_msg_id": self.saved_msg_id,
                "channel_id": self.channel_id}
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class Habarchi:
    def __init__(self, client: TelegramClient, state: State, fallback_delay: float):
        self.client = client
        self.state = state
        self.fallback_delay = fallback_delay
        self.me_id = 0
        self.channel: types.Channel | None = None
        self.group: types.Channel | None = None
        self.comment_msg: types.Message | None = None  # Saved Messages dagi belgilangan xabar
        self.choices: list[types.Channel] = []  # oxirgi .kanal ro'yxati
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
        if self.channel is None:
            LOG.warning("Kanal tanlanmagan. Telegram'da Saved Messages ga .kanal deb yozing")
            self.choices = await self.list_chats()
            await self.send_long("me", "🤖 Habarchi ishga tushdi, lekin kanal tanlanmagan.\n\n"
                                 + self.choices_text() + "\n\n" + HELP)

        await self.load_comment()
        LOG.info("Comment: %s | holat: %s", self.describe(), "ON" if self.state.enabled else "OFF")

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
            self.comment_msg = await self.client.get_messages("me", ids=self.state.saved_msg_id)
            if self.comment_msg is None:
                LOG.warning("Belgilangan xabar Saved Messages dan o'chib ketgan")

    def describe(self) -> str:
        if self.comment_msg is not None:
            kind = "media + matn" if self.comment_msg.media else "matn"
            return f"Saved Messages #{self.comment_msg.id} ({kind}): {self.comment_msg.raw_text[:50]!r}"
        if self.state.text:
            return repr(self.state.text[:50])
        return "YO'Q — .set bilan belgilang"

    def payload(self) -> types.Message | str | None:
        return self.comment_msg if self.comment_msg is not None else self.state.text

    # ---------- asosiy ish ----------

    async def on_message(self, event: events.NewMessage.Event) -> None:
        msg = event.message
        cid = getattr(msg.peer_id, "channel_id", None)
        if cid is None:
            if msg.out and event.chat_id == self.me_id and msg.raw_text.startswith("."):
                await self.on_command(event)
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
        """Asosiy (eng tez) yo'l: kanal posti guruhga avtomatik forward bo'lganda unga reply."""
        msg = event.message
        fwd = msg.fwd_from
        if not (fwd and isinstance(fwd.saved_from_peer, types.PeerChannel)
                and fwd.saved_from_peer.channel_id == self.channel.id):
            return
        if not self.state.enabled or not self.payload():
            return
        if not self.claim(fwd.saved_from_msg_id, msg.grouped_id):
            return
        await self.send(self.group, reply_to=msg.id, posted_at=fwd.date.timestamp(), post_id=fwd.saved_from_msg_id)

    async def on_channel_post(self, event: events.NewMessage.Event) -> None:
        """Zaxira yo'l: guruhdan forward kelmay qolsa, biroz kutib comment_to orqali yozadi."""
        msg = event.message
        if not self.state.enabled or not self.payload():
            return
        channel = self.channel
        await asyncio.sleep(self.fallback_delay)
        if channel is not self.channel or not self.claim(msg.id, msg.grouped_id):
            return
        LOG.info("Guruhdan forward kelmadi, zaxira yo'l bilan yozilmoqda (post #%s)", msg.id)
        await self.send(self.channel, comment_to=msg.id, posted_at=msg.date.timestamp(), post_id=msg.id)

    async def send(self, chat, *, posted_at: float, post_id: int, **kwargs) -> None:
        try:
            await self.client.send_message(chat, self.payload(), **kwargs)
            LOG.info("Post #%s ga comment yozildi (~%.1f s)", post_id, time.time() - posted_at)
        except errors.FloodWaitError as exc:
            LOG.error("Telegram cheklovi: %s soniya kutish kerak", exc.seconds)
        except errors.RPCError as exc:
            LOG.error("Comment yozilmadi (post #%s): %s", post_id, exc)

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
            if reply is not None:
                self.state.saved_msg_id, self.state.text = reply.id, None
            elif arg:
                self.state.saved_msg_id, self.state.text = None, arg
            else:
                await event.reply(HELP)
                return
            self.state.save()
            await self.load_comment()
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
    try:
        api_id, api_hash = int(os.environ["API_ID"]), os.environ["API_HASH"]
    except (KeyError, ValueError):
        sys.exit(".env faylida API_ID va API_HASH to'ldirilishi kerak (.env.example ga qarang)")

    state = State(STATE_FILE)
    if state.text is None and state.saved_msg_id is None and os.environ.get("COMMENT_TEXT"):
        state.text = os.environ["COMMENT_TEXT"]

    client = TelegramClient(str(BASE / os.environ.get("SESSION", "habarchi")), api_id, api_hash)
    await client.start()  # birinchi marta: telefon raqam, kod va (bo'lsa) 2FA parol so'raydi
    me = await client.get_me()
    LOG.info("Akkaunt: %s (@%s)", me.first_name, me.username)

    bot = Habarchi(client, state, float(os.environ.get("FALLBACK_DELAY", "1.5")))
    bot.me_id = me.id
    await bot.setup(os.environ.get("CHANNEL", "").strip())

    client.add_event_handler(bot.on_message, events.NewMessage())
    LOG.info("Ishga tushdi. Yangi postlar kutilmoqda...")
    await client.run_until_disconnected()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
