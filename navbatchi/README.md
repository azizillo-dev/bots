# Navbatchi Telegram boti

Yotoqxona qavatlari uchun mustaqil axlat navbati. Har qavatning guruh, xona ro'yxati, eslatma vaqti va tarixi alohida. Bajarilgan navbatdagi xona ertangi kunga tayyorlanadi; bajarilmagan navbat ertasi kuni **to'kilmadi** deb qayd etilib, keyingi xonaga o'tadi.

## Ishga tushirish

1. Telegramdagi **@BotFather** orqali bot ochib, token oling.
2. `.env.example` nusxasini `.env` deb saqlang. `BOT_TOKEN` va `ADMIN_IDS` qiymatlarini kiriting. `ADMIN_IDS` — katta adminlarning raqamli Telegram ID lari, vergul bilan ajratiladi. O'z ID ingizni botdagi **Mening ID** tugmasidan bilasiz.
3. Linux serverda loyiha papkasiga kiring va virtual muhit tayyorlang:

   ```bash
   cd /bot/joylashgan/navbatchi
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   cp .env.example .env
   nano .env
   ```

4. `.env` ichidagi token va admin ID ni saqlagach, botni `screen` ichida ishga tushiring:

   ```bash
   screen -S navbatchi
   cd /bot/joylashgan/navbatchi
   source .venv/bin/activate
   python bot.py
   ```

   Ishlayotgan sessiyadan chiqish: **Ctrl+A**, keyin **D**. Qayta kirish: `screen -r navbatchi`. To'xtatish: sessiyaga kirib **Ctrl+C**.

Bir token bilan botning faqat **bitta nusxasini** ishga tushiring. Bot long polling ishlatadi; server doim yoqilgan bo'lishi kerak. SQLite bazasi loyiha papkasidagi `navbatchi.sqlite3` faylida saqlanadi; uni muntazam zaxiralang.

## Sozlash

1. Botni har qavat guruhiga qo'shing va **admin** qiling. Guruh a'zolari qo'shilishi yoki chiqishini aniqlash uchun admin huquqi zarur.
2. Guruhda `/start` yuboring. Bot qavat raqamlari tugmalarini chiqaradi. Yoki botning shaxsiy chatida **Admin panel → Botni guruhga qo'shish** tugmasidan foydalaning. Bot allaqachon guruhda bo'lsa, guruhda `/start` yuborish admin panelida shu guruhni ko'rsatadi. 8-qavat tanlansa, 801–812 xonalar yaratiladi.
3. Shaxsiy chatda **Admin panel → Qavat → Eslatma vaqti** orqali vaqtni tanlang. **Xonalarni sozlash** orqali xona ro'yxatini kiriting. Maxsus vaqt yoki xona ro'yxati uchun bot yuborgan savolga matn bilan javob beriladi. Vaqt `.env` dagi `TIMEZONE` ga nisbatan olinadi.
4. Talaba botga `/start` yuborib, **Xonaga yozilish** tugmasidan qavat va xonasini tanlaydi. Admin **So'rovlar** bo'limida tasdiqlaydi yoki **A'zolar** bo'limida talabani to'g'ridan-to'g'ri xonaga biriktiradi. Bot uning o'sha qavat guruhiga a'zoligini tekshiradi.
5. Har kuni belgilangan vaqtda bot guruhda navbatdagi xonadagilarni belgilab xabar yuboradi. Botga `/start` yuborganlarga shaxsiy eslatma ham keladi. Xona a'zosi yoki admin guruhdagi **To'kdim** tugmasini bosadi.

**Admin panel:** qavat holati, a'zolar, so'rovlar, tarix, eslatma vaqti, xonalar va qavat adminlari tugmalar bilan boshqariladi. Katta admin barcha qavatlar holatini ko'radi, tanilgan foydalanuvchilarga admin huquqi beradi va **Broadcast** tugmasi orqali guruhlar yoki shaxsiy chatlarga xabar yuboradi. Xabar matni yuborishdan oldin tasdiqlanadi.

**Admin huquqi:** Guruhdagi administrator o'sha guruhga ulangan qavatni boshqara oladi. Agar qavat hali ulanmagan bo'lsa, panel guruhni ulashni taklif qiladi. **Mening ID** tugmasi sizning raqamli ID ingizni ko'rsatadi; katta admin huquqi ishlamasa, uni `.env` dagi `ADMIN_IDS` bilan solishtiring.

**Telegram cheklovi:** Bot API guruhning barcha a'zolarini birdan ro'yxat qilib bermaydi. Bot qo'shilish/chiqish hodisalari va bot ko'rgan xabarlar orqali a'zolarni yig'adi. Oldindan guruhda turgan, bot bilan hali aloqaga chiqmagan talaba admin panelida ko'rinmasligi mumkin; unga `/register` yuborishni ayting. Bot guruhga qo'shilish hodisalarini olishi uchun admin bo'lishi kerak. Oddiy xabarlarni ham kuzatish kerak bo'lsa @BotFather dagi **Group Privacy** sozlamasini o'chiring. Shaxsiy xabar uchun talaba botga birinchi bo'lib `/start` yuborishi shart.

## Ixtiyoriy buyruqlar

Asosiy boshqaruv tugmalar orqali ishlaydi. Quyidagi buyruqlar ham ishlaydi:

| Buyruq | Kim uchun | Vazifa |
|---|---|---|
| `/setup 8` | Guruh admini, guruhda | Guruhni qavatga ulash |
| `/time 08:00` | Qavat admini, guruhda | Kunlik eslatma vaqti |
| `/rooms 801 802 803` | Qavat admini, guruhda | Xonalar tartibi; navbat birinchi xonadan boshlanadi |
| `/register` | Talaba, guruhda | Admin ro'yxatida paydo bo'lish |
| `/join 8 803` | Talaba, shaxsiy chatda | Xonaga biriktirish so'rovi |
| `/my` | Talaba | O'z xonasi va bugungi navbati |
| `/id` | Hamma | O'z Telegram ID sini ko'rish |
| `/admin`, `/status`, `/history` | Admin | Panel, holat, oxirgi 10 navbat |
| `/overview` | Katta admin | Barcha qavatlar holati |
| `/admin_add ID`, `/admin_remove ID` | Katta admin, shaxsiy chatda | Barcha qavatlar uchun admin |
| `/floor_admin ID 8`, `/floor_admin_remove ID 8` | Katta admin, shaxsiy chatda | Bitta qavat uchun admin |
| `/broadcast groups Matn` | Katta admin, shaxsiy chatda | Barcha ulangan guruhlarga xabar |
| `/broadcast users Matn` | Katta admin, shaxsiy chatda | Botni boshlagan barcha foydalanuvchilarga xabar |

Broadcast yuborishdan oldin tasdiqlash tugmasi chiqadi. Yetib bormagan xabarlar soni admin chatida ko'rsatiladi.

## Tekshirish

`python -m unittest -v` navbat aylanishi, o'tkazib yuborilgan kunlar va tasdiqlash huquqini tekshiradi.

Telegram Bot API: [guruh a'zolari va adminlari](https://core.telegram.org/bots/api#getchatmember), [a'zolik yangilanishlari](https://core.telegram.org/bots/api#chatmemberupdated), [shaxsiy suhbatni boshlash](https://core.telegram.org/bots/features#deep-linking).
