# Habarchi

Kanalga yangi post chiqishi bilan **sizning akkauntingizdan** birinchi bo'lib comment yozadigan userbot (Telethon).

## Qanday ishlaydi

Kanalga post tushganda Telegram uni avtomatik ravishda kanalga ulangan comment guruhiga forward qiladi.
Bot kanal posti signalini olishi bilan guruhdagi o'sha forward'ni so'rab oladi (~80 ms) va darhol unga reply yozadi,
bu reply post ostida comment bo'lib ko'rinadi. Katta guruhlarda Telegram guruh xabarlari signalini yubormaydi,
shuning uchun asosiy yo'l kanal signali orqali; guruh signali kelsa u ham ishlatiladi.
Bitta postga faqat bitta comment yoziladi, albom bo'lsa ham.

## O'rnatish (server)

```bash
cd habarchi
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env        # API_ID va API_HASH ni to'ldiring
```

`API_ID` va `API_HASH` ni https://my.telegram.org saytidan olasiz: **API development tools** bo'limida ilova yaratiladi.

## Birinchi ishga tushirish (akkauntni ulash)

```bash
python bot.py
```

Bot telefon raqamingizni, Telegram'ga kelgan kodni va 2 bosqichli parolingizni (agar bo'lsa) so'raydi.
Kanal hali tanlanmagan bo'lsa, bot Saved Messages ga commentlari yoqilgan kanal va guruhlaringiz ro'yxatini yuboradi.
U yerda `.kanal N` deb tanlaysiz (kanalning comment guruhini tanlasangiz ham bo'ladi). Tanlov `state.json` ga saqlanadi.

Shundan keyin `habarchi.session` fayli paydo bo'ladi va keyingi ishga tushirishlarda qayta so'ramaydi.

> ⚠️ `habarchi.session` sizning akkauntingizga to'liq kirish beradi. Uni hech kimga bermang.

## screen ichida doimiy ishlatish

```bash
screen -U -S habarchi
source venv/bin/activate
python bot.py
# Ctrl+A, keyin D — screen dan chiqish (bot ishlashda davom etadi)
screen -r habarchi   # qaytib kirish
```

## Boshqaruv boti (tavsiya etiladi)

`.env` ga `BOT_TOKEN` (@BotFather dan) yozilgan bo'lsa, o'sha botga `/start` bosing:

- **📢 Kanal tanlash** — commentlari yoqilgan kanal va guruhlaringiz tugmalar bilan (sahifalab, qidiruv bilan)
- **✍️ Comment belgilash** — bosing va botga xabar yuboring (matn, rasm, video, stiker, forward): o'sha xabar comment bo'ladi
- **⏸ O'chirish / ▶️ Yoqish**, **🧪 Test**

Comment baribir **sizning akkauntingizdan** yoziladi, bot faqat boshqaruv paneli. Botni faqat siz boshqara olasiz.
Comment qilib yuborgan xabaringizni bot chatidan o'chirmang.

## Saved Messages buyruqlari (muqobil)

Telegram'dagi **Saved Messages** (Избранное) ichida yoziladi:

| Buyruq | Nima qiladi |
|---|---|
| `.kanal` | Commentlari yoqilgan kanal va guruhlaringiz ro'yxati |
| `.kanal so'z` | Nomida shu so'z bor kanallarni qidirish |
| `.kanal N` | Oxirgi ro'yxatdagi N-raqamlisini tanlash (botni o'chirmasdan) |
| `.set` (biror xabarga reply qilib) | O'sha xabar comment bo'ladi: matn, rasm, video, stiker, formatlash bilan |
| `.set matn` | Comment shu matn bo'ladi |
| `.on` / `.off` | Yoqish / o'chirish |
| `.test` | Commentni Saved Messages'ga namuna qilib yuboradi |
| `.status` | Hozirgi holat |

Belgilangan xabarni Saved Messages'dan o'chirib yubormang, chunki bot uni o'sha yerdan oladi.

## Tezlik bo'yicha maslahatlar

- Serverni Telegram serverlariga yaqin joyda (Yevropa, masalan Amsterdam yoki Frankfurt) oling.
- `cryptg` o'rnatilgan bo'lsa, shifrlash tezroq ishlaydi (u `requirements.txt` da bor).
- Akkaunt kanalga ham, comment guruhiga ham a'zo bo'lishi kerak. Bot buni o'zi tekshiradi va kerak bo'lsa qo'shiladi.
- Logda har bir comment necha soniyada yozilgani ko'rinadi.
