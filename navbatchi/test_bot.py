import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from bot import Bot, Store


ZONE = ZoneInfo("Asia/Tashkent")


class FakeTelegram:
    def __init__(self):
        self.sent = []
        self.next_id = 1
        self.memberships = {}

    def call(self, method, **params):
        if method == "getMe":
            return {"id": 777, "username": "test_navbatchi_bot"}
        if method == "sendMessage":
            self.sent.append(params)
            result = {"message_id": self.next_id}
            self.next_id += 1
            return result
        if method == "getChatMember":
            return {"status": self.memberships.get(params["user_id"], "administrator" if params["user_id"] == 777 else "member")}
        if method in ("answerCallbackQuery", "editMessageReplyMarkup"):
            return True
        raise AssertionError(method)


class RotaTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.api = FakeTelegram()
        self.bot = Bot(self.store, self.api, {999}, ZONE, "08:00")
        self.floor_id = self.store.setup("8", -800, "8-qavat", "08:00")
        for uid, private in [(1, True), (2, False), (3, True)]:
            self.store.user({"id": uid, "first_name": f"Talaba {uid}"}, private)
            self.store.member(-800, {"id": uid, "first_name": f"Talaba {uid}"})
        self.store.execute("INSERT INTO assignments(floor_id,user_id,room) VALUES(?,?,?)", (self.floor_id, 1, "801"))
        self.store.execute("INSERT INTO assignments(floor_id,user_id,room) VALUES(?,?,?)", (self.floor_id, 2, "801"))

    def test_reminder_completion_and_next_day(self):
        self.bot.tick(datetime(2026, 10, 28, 7, 59, tzinfo=ZONE))
        self.assertEqual(0, len(self.api.sent))
        self.bot.tick(datetime(2026, 10, 28, 8, 0, tzinfo=ZONE))
        self.bot.tick(datetime(2026, 10, 28, 8, 10, tzinfo=ZONE))
        self.assertEqual(2, len(self.api.sent))  # group and one opted-in private user
        self.assertIn("Talaba 1", self.api.sent[0]["text"])
        self.assertIn("Talaba 2", self.api.sent[0]["text"])
        duty = self.store.current_duty(self.floor_id)
        self.bot.handle_callback({"id": "cb", "from": {"id": 1, "first_name": "Talaba 1"},
                                  "data": f"done:{duty['id']}",
                                  "message": {"chat": {"id": -800, "type": "supergroup"}, "message_id": 1}})
        self.assertEqual("done", self.store.current_duty(self.floor_id)["status"])
        self.bot.tick(datetime(2026, 10, 29, 8, 0, tzinfo=ZONE))
        self.assertEqual("802", self.store.current_duty(self.floor_id)["room"])

    def test_missed_days_rotate_and_are_recorded(self):
        self.bot.tick(datetime(2026, 10, 28, 8, 0, tzinfo=ZONE))
        self.bot.tick(datetime(2026, 10, 30, 8, 0, tzinfo=ZONE))
        duties = self.store.all("SELECT room,status FROM duties ORDER BY duty_date")
        self.assertEqual([("801", "missed"), ("802", "missed"), ("803", "pending")],
                         [(d["room"], d["status"]) for d in duties])

    def test_other_room_cannot_complete(self):
        self.bot.tick(datetime(2026, 10, 28, 8, 0, tzinfo=ZONE))
        duty = self.store.current_duty(self.floor_id)
        self.bot.handle_callback({"id": "cb", "from": {"id": 3, "first_name": "Talaba 3"},
                                  "data": f"done:{duty['id']}",
                                  "message": {"chat": {"id": -800, "type": "supergroup"}, "message_id": 1}})
        self.assertEqual("pending", self.store.current_duty(self.floor_id)["status"])

    def test_join_requires_admin_approval(self):
        self.bot.handle_message({"chat": {"id": 3, "type": "private"},
                                 "from": {"id": 3, "first_name": "Talaba 3"},
                                 "text": "/join 8 803"})
        self.assertIsNone(self.store.one("SELECT room FROM assignments WHERE floor_id=? AND user_id=3", (self.floor_id,)))
        self.assertEqual("803", self.store.one("SELECT room FROM join_requests WHERE floor_id=? AND user_id=3", (self.floor_id,))["room"])
        self.bot.handle_callback({"id": "approve", "from": {"id": 999, "first_name": "Admin"},
                                  "data": f"requestyes:{self.floor_id}:3",
                                  "message": {"chat": {"id": 999, "type": "private"}, "message_id": 10}})
        self.assertEqual("803", self.store.one("SELECT room FROM assignments WHERE floor_id=? AND user_id=3", (self.floor_id,))["room"])

    def test_group_admin_can_link_floor_with_button(self):
        self.store.group({"id": -900, "type": "supergroup", "title": "9-qavat guruhi"})
        self.api.memberships[4] = "administrator"
        self.bot.handle_message({"chat": {"id": 4, "type": "private"},
                                 "from": {"id": 4, "first_name": "Guruh admini"}, "text": "/admin"})
        self.assertIn("setupgroup:-900", str(self.api.sent[-1]["reply_markup"]))
        self.assertNotIn("ruxsat oling", self.api.sent[-1]["text"])
        self.bot.handle_callback({"id": "link", "from": {"id": 4, "first_name": "Guruh admini"},
                                  "data": "link:-900:9",
                                  "message": {"chat": {"id": 4, "type": "private"}, "message_id": 2}})
        self.assertEqual(-900, self.store.one("SELECT chat_id FROM floors WHERE number='9'")["chat_id"])

    def test_new_floor_after_reminder_time_starts_tomorrow(self):
        self.store.group({"id": -901, "type": "supergroup", "title": "10-qavat"})
        self.bot.link_group(-901, "10", 999, 999, datetime(2026, 10, 28, 18, 0, tzinfo=ZONE))
        floor = self.store.one("SELECT * FROM floors WHERE number='10'")
        self.assertEqual("2026-10-29", floor["start_date"])
        self.bot.tick(datetime(2026, 10, 28, 18, 1, tzinfo=ZONE))
        self.assertIsNone(self.store.current_duty(floor["id"]))
        self.bot.tick(datetime(2026, 10, 29, 8, 0, tzinfo=ZONE))
        self.assertEqual("1001", self.store.current_duty(floor["id"])["room"])

    def test_join_buttons_create_request(self):
        self.bot.handle_callback({"id": "join", "from": {"id": 3, "first_name": "Talaba 3"},
                                  "data": f"joinrequest:{self.floor_id}:803",
                                  "message": {"chat": {"id": 3, "type": "private"}, "message_id": 5}})
        self.assertEqual("803", self.store.one("SELECT room FROM join_requests WHERE floor_id=? AND user_id=3", (self.floor_id,))["room"])

    def test_admin_time_button(self):
        self.bot.handle_callback({"id": "time", "from": {"id": 999, "first_name": "Admin"},
                                  "data": f"settime:{self.floor_id}:07:00",
                                  "message": {"chat": {"id": 999, "type": "private"}, "message_id": 4}})
        self.assertEqual("07:00", self.store.one("SELECT remind_time FROM floors WHERE id=?", (self.floor_id,))["remind_time"])

    def test_broadcast_button_asks_for_text_and_confirmation(self):
        admin = {"id": 999, "first_name": "Admin"}
        private_message = {"chat": {"id": 999, "type": "private"}, "message_id": 4}
        self.bot.handle_callback({"id": "target", "from": admin, "data": "broadcasttarget:groups", "message": private_message})
        self.assertEqual(("broadcast", "groups"), self.bot.pending_inputs[(999, 999)])
        self.bot.handle_message({"chat": {"id": 999, "type": "private"}, "from": admin, "text": "Ertaga yig'ilish"})
        self.assertEqual(("groups", "Ertaga yig'ilish"), self.bot.broadcast_drafts[999])
        self.bot.handle_callback({"id": "confirm", "from": admin, "data": "broadcast:yes", "message": private_message})
        self.assertTrue(any(m["chat_id"] == -800 and m["text"] == "Ertaga yig'ilish" for m in self.api.sent))


if __name__ == "__main__":
    unittest.main()
