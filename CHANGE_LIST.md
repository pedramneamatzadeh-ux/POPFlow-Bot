# 📋 لیست تغییرات و تصمیمات پروژه POPFlow-Bot

> مرجع زندهٔ پروژه؛ پس از هر تغییر به‌روزرسانی می‌شود.
> آخرین به‌روزرسانی: ۲۰۲۶-۱۲-۳۱ (**v1.0.8** — رفع باگ آفست UTF-16؛ بولد/نقل‌قول دقیقاً روی مقدار درست)

---

## 🗂️ خلاصه وضعیت

| وضعیت | موارد |
|---|---|
| 🔴 در حال بررسی | — |
| 🟡 در انتظار تصمیم / جزئیات | ۱) آیدی عددی چنل تست/اصلی/عکس در `.env` خالی است و باید پر شود |
| ⚪ در صف اجرا | ۱) تست دستی روی تلگرام واقعی (چنل تست + چنل اصلی + ربات آپلودر)؛ ۲) هماهنگ‌سازی endpointهای API با Uploader-Bot-V2 (نام/شکل فیلدها) |
| 🟢 انجام شده | **v1.0.0** اسکلت؛ **v1.0.1** شناسه با دقیقه؛ **v1.0.2** قواعد بولد/نقطهٔ «•»/کرش پنل؛ **v1.0.3** رفع کرش راه‌اندازی؛ **v1.0.4** قالب واقعی پست + متادیتا + انصراف؛ **v1.0.5** شناسایی پست طبق راهنمای سبک مدل ۲؛ **v1.0.6** مدل ۱ هم پست + تصمیم‌ها؛ **v1.0.7** قالب‌بندی قطعی + تمیزکاری مارکداون؛ **v1.0.8** اصلاح آفست UTF-16 (۱۵۷ تست سبز) |

---

## 🟡 در انتظار تصمیم / جزئیات

1. **تصمیم‌های نهایی شناسایی پست (پاسخ کاربر، v1.0.6)** — دیگر باز نیستند:
   - **نقل‌قول در چنل تست**: بله، ربات خلاصه و هشدارها را نقل‌قول می‌کند (ممنوعیت راهنما فقط
     برای هوش مصنوعیِ پست‌ساز است، نه برای ربات).
   - **مدل ۱ و مدل ۲**: هر دو «پست» حساب می‌شوند و همان تغییرات خودکار رویشان اعمال می‌شود
     (باکس دانلودِ مدل ۱ دست‌نخورده می‌ماند و بولد/نقل‌قول نمی‌شود).
   - **پیام‌های غیرپستی چنل تست**: فعلاً نادیده گرفته می‌شوند؛ فقط دکمهٔ «ثبت به‌عنوان پست»
     برایشان می‌آید (در inbox ذخیره و به ادمین اطلاع داده می‌شود).
   - **ژانرها در کارت متادیتا**: بدون `#` و یکدست («درام، نظامی») — تصمیم کاربر.
   - **`season` برای خط «- سینمایی»**: مقدار «سینمایی» ذخیره می‌شود.
   - **دیتابیس**: فعلاً فقط تست است؛ تغییر اسکیم اگر لازم شد با پرسیدن از کاربر انجام می‌شود.
2. **آیدی چنل‌ها** — `TEST_CHANNEL_ID`، `MAIN_CHANNEL_ID`، `PHOTO_CHANNEL_ID` در
   `.env.example` خالی‌اند؛ بعد از اولین اجرا از پنل تنظیمات هم قابل ثبتند.
3. **آیدی ادمین‌ها** — `ADMIN_IDS` خالی است؛ فقط مالک `5240053330` دسترسی دارد
   تا ادمین‌ها از پنل تنظیمات اضافه شوند.

---

## 🟢 انجام شده (v1.0.0 → v1.0.4)

### الف) هسته و معماری
- `main.py` — preflight (`config.validate()` + `db.init()` + چک چنل‌ها) و
  `run_polling(drop_pending_updates=True)`؛ لاگ‌های httpx/httpcore در WARNING تا توکن
  در لاگ نیفتد.
- `bot/application.py` — ساخت Application، ثبت هندلرها (منو، فیلترها، چنل تست،
  کالبک‌ها، ورودی متن)، تسک اسکژولر در `post_init/post_shutdown`، هندلر خطا که به
  مالک خبر می‌دهد.
- `bot/config.py` — `.env` + `Config` + اعتبارسنجی؛ پارس کانال (`@username` یا
  `-100…`)، پارس اسلات، پارس bool.
- `bot/constants.py` — `BOT_VERSION="1.0.0"`، پیام‌ها، سقف‌ها (متن ۴۰۹۶، کپشن ۱۰۲۴،
  ۱۲ دکمه، ۴ در هر ردیف)، انواع دکمه و رنگ، حالت‌های مدیا، وضعیت‌ها.
- `bot/utils.py` — `normalize_digits` (اعداد فارسی/عربی)، `fmt_tehran` (جلالی +
  ساعت تهران)، `tehran_from_utc/tehran_to_utc_iso`، `build_message_link`
  (`t.me/c/…` برای سوپرگروه/چنل)، `safe_edit_or_send` (خطای "not modified" = موفق)،
  `entities_json/json_to_entities/merge_entities/dicts_to_entities`، `parse_time_input`،
  `build_post_code` (`#P<YYYYMMDD>_<HHMM>` — دقیقه همیشه میآید، مثلاً ۲:۱۵ ⇒ `#P20261228_0215`)، `now_tehran`،
  `normalize_photo_url`، `extract_forward_post_link`، `resolve_chat_target`،
  `extract_forwarded_message_target`، `parse_telegram_message_link`، مدیریت پیام‌های پنل.
- `bot/decorators.py` — `owner_only` و `admin_only` (فقط مالک/ادمین؛ به بقیه
  پاسخ نمی‌دهند).
- `bot/keyboards.py` — `ib()` با رنگ خودکار (success/danger/primary)، ردیف‌های منو
  و فیلترها، دکمهٔ `flow:cancel`.

### ب) دیتابیس (SQLite، فایل `popflow.db`)
- `bot/database/core.py` — Connection (WAL، `foreign_keys`) + اسکیما + `Database`.
- جدول‌ها: `settings` (JSON هر کلید)، `admins`، `channels(role,chat_id,title,username)`،
  `posts`، `anime_meta` (`UNIQUE(anime_name,season,part)`)، `bot_messages`، `inbox`،
  `api_tokens`.
- `settings.py` — `_import_env_settings` فقط کلیدهای غایب را seed می‌کند (پنل بعد
  از اولین اجرا مرجع است)؛ `_apply_settings_to_config` مقادیر را sanitise می‌کند.
- `posts.py` — چرخهٔ وضعیت `new→tentative→confirmed→publishing→published|failed`
  و `cancelled`؛ `set_tentative` (هرگز منتشر نمی‌کند؛ روی پست `confirmed` وضعیت را به
  `tentative` برمی‌گرداند)، `clear_tentative`، `confirm_post`، `cancel_post`،
  `claim_post_for_publish`، `mark_published`، `mark_failed`، `retry_post`،
  `list_due_posts`، `occupied_slot_times`، `list_by_date/list_date_range`،
  `post_code_exists` (غیر از خود پست)، `post_at_slot` (پست فعال در یک دقیقهٔ مشخص)، فیلترهای `all|unscheduled|tentative|confirmed|published|failed|cancelled|active`.
- `meta.py` — `upsert_meta` فقط کلیدهای داده‌شده را به‌روز می‌کند (تغییر جزئی،
  `genres` و بقیه حفظ می‌شوند)؛ `bot_messages` برای نادیده‌گرفتن پیام‌های خود ربات.
- `messages.py` — `inbox` برای پیام‌های غیرانیمهٔ چنل تست + `handled`.

### ج) خدمات (services)
- `fields.py` — قالب‌بندی خودکار پست:
  - بولدِ **مقدارِ بعد از برچسب** برای `رده سنی / امتیاز / سال انتشار`
  - بولدِ **اعداد** در `فصل / پارت / تعداد قسمت / مدت زمان`
  - **نقل‌قول** برای `خلاصه داستان/خلاصه/داستان` و `هشدار/اخطار/توجه`
  - `format_post_entities` فقط entity اضافه می‌کند (متن دست نمی‌خورد، idempotent)،
    به‌علاوهٔ `needs_formatting` و `preview_formatted_text`.
- `post_parse.py` — استخراج متادیتا از **متن خود پست**: `anime_name, season, part,
  episodes, summary, score, genres, age_rating, release_year, release_season, studio`؛
  اعداد فارسی → انگلیسی (`۸.۶` → `8.6`)؛ ردهٔ سنی با نماد (`+16`، `PG-13`) حفظ می‌شود؛
  عنوان فقط وقتی fallback می‌شود که متن واقعاً برچسب پست داشته باشد (`found_label`) تا
  متن معمولی اشتباهاً پست تشخیص داده نشود. `has_any_metadata`, `looks_like_post`,
  `FIELD_KEYS`.
- `buttons.py` — `normalize_buttons` (حداکثر ۱۲، حداکثر ۴ در هر ردیف، شماره‌گذاری
  دوباره)، `build_buttons_markup` (callback `pop:<post_id>:<idx>`)، `move_button`
  (بالا/پایین/چپ/راست/ردیف جدید)، `serialize/deserialize`، برچسب‌ها و آیکن‌ها.
- `slots.py` — `parse_slot`، `find_free_slot(slots, now_local, occupied_fn,
  lookahead_days=7, min_lead_minutes=5)` (از اسلات‌های گذشته و اشغال‌شده رد می‌شود و
  در صورت لزوم به فردا می‌رود)، `validate_future_schedule`.
- `publisher.py` — `publish_post` با `copy_message` از چنل تست + `edit_message_reply_markup`
  برای دکمه‌ها؛ fallbackها: عکس → پیش‌نمایش لینک → متن ساده؛ `PublishResult(ok, message_id,
  error, mode_used)`؛ `send_post_preview` برای پیش‌نمایش در پی‌وی.
- `notify.py` — `notify_admins` (به همهٔ مالک/ادمین‌ها) و `notify_owner`.
- `scheduler.py` — `process_due_posts(bot, now_utc=None)` فقط پست‌های `confirmed` را
  با `claim_post_for_publish` برمی‌دارد (بدون ارسال تکراری) و منتشر می‌کند؛ در خطا
  `failed` می‌گذارد و به ادمین‌ها خبر می‌دهد؛ `scheduler_loop` هر ۱۵ ثانیه.
- `channel_panel.py` — پنل پین‌شدهٔ چنل تست: نمای هفتگی (`build_week_view`) و نمای روز
  (`build_day_view`) با دکمهٔ لینک به همان پست در چنل تست؛ `send_or_update_panel`
  (ساخت/ویرایش/پین)، `refresh_panel`، `schedule_refresh` (ضربان + همگام‌سازی)،
  `handle_panel_callback` (`cp:w`, `cp:d:<ISO>`, `cp:r`, `cp:p`) فقط برای ادمین‌ها.
- `api_tokens.py` — `create_token` (PBKDF2، خام فقط یک‌بار)، `verify_token`،
  `list_tokens`, `revoke_token`.
- `pv.py` — `render_panel` (ارسال یا ویرایش همان پیام پنل)، `close_panel` (پیام
  بسته‌شدن)، `get_flow/clear_flow` (وضعیت گفت‌وگوی چندمرحله‌ای).
- `post_flow.py` — `is_test_chat`، `create_post_from_message`، `apply_auto_format`
  (ویرایش همان پیام چنل تست با entityهای اضافه‌شده)، `send_dot_message`، `update_dot_code`
  (ویرایش «•» به `#P…`)، `set_tentative_time`، `find_auto_slot`، `notify_new_post`،
  `handle_channel_post` (پیام جدید)، `handle_channel_edit` (ویرایش پیام؛ اگر
  `meta_status` پست `new` باشد متادیتا را دوباره استخراج می‌کند تا ویرایش دستی
  ادمین بازنویسی نشود).

### د) هندلرها
- `base.py` — `/start` و منوی اصلی؛ `📂 مدیریت پستها`؛ `📋 پنل چنل تست`؛
  `➕ ثبت دستی پست`؛ `💾 بکاپ` (زیپ دیتابیس، بدون `.env`)؛ `handle_unknown_text`؛
  `start_manual_post`.
- `posts.py` — `dispatch_callback` برای همهٔ کالبک‌ها:
  - فهرست/فیلتر/صفحه: `pl:<filter>:<page>`, `pmain`, `padd`
  - جزئیات: `pd:<id>`
  - زمان‌بندی: `ps/pm/pdy/phr/pmn/pcu:<id>[:y:m:d:h[:min]]` (و `pcf/pcfy/pcfn` تأیید
    نهایی، `pcx/pcxy/pcxn` لغو)
  - دکمه‌ها: `pb/pbi/pbe/pbv/pbs/pbm/pbd/pbt:<id>[:idx][:dir|style|type]`
  - عکس/لینک: `pi/pim/pia:<id>`
  - متادیتا: `px/pxf/pxe/pxa/pxr:<id>`
  - حذف: `pdel/pdely/pdeln:<id>`، ثبت پیام غیرانیمه: `np_reg:<chat>:<msg>`،
    لینک دکمهٔ پست: `pop:<post_id>:<idx>`
  - تفویض به `settings.settings_callback` (`st:*`) و
    `channel_panel.handle_panel_callback` (`cp:*`).
- `inputs.py` — `handle_text_input` برای flowهای `minute`، `btn_text`، `btn_value`،
  `image_link`، `meta_edit`، `manual_post` و `st_admin/st_channel/st_slots`.
- `settings.py` — پنل تنظیمات مالک: `st:panel|admins|adm_add|adm_del:<id>|channels|
  ch_set:<role>|ch_del:<role>|slots|slots_edit|toggles|tg:<key>|api|api_token|backup|close`؛
  `_precheck_chat` (`get_chat` + `get_chat_member` ادمین/سازنده)؛ `_send_backup`.
- `channel.py` — اتصال نازک به `post_flow.handle_channel_post/handle_channel_edit`.

### ه) API فقط‌خواندنی
- `bot/api/store.py` — `Storage` با `mode=ro` و `PRAGMA query_only=1`؛
  `meta_by_key`, `meta_list`, `meta_count`, `post_by_code`, `post_list`, `post_count`,
  `verify_token`؛ فیلدهای عمومی `POST_PUBLIC_FIELDS` (بدون متن پست) و `META_FIELDS`.
- `bot/api/server.py` — `load_settings` از `POPFLOW_API_DB/HOST/PORT/MAX_LIMIT/RATE_LIMIT`؛
  `ApiHandler` فقط `GET/HEAD` (بقیه 405)، `/healthz` بدون احراز هویت، Bearer یا
  X-API-Key، `/v1/meta`، `/v1/meta/list`، `/v1/posts`، `/v1/posts/<code>`؛
  `RateLimiter`، `Cache-Control: no-store`؛ `build_server`.
- `bot/api/cli.py` — `token-create`, `token-list`, `token-revoke`, `serve`.

### و) تست‌ها (۱۵۷ تست، همه سبز)
`tests/fakes.py` (فِیکهای تلگرام: FakeUser/FakeChat/FakeMessage/FakeBot/FakeQuery/
FakeContext/make_update) +
`test_fields` (۲۷) · `test_parse` (۱۶) · `test_buttons` (۱۰) · `test_db` (۱۵) ·
`test_views` (۱۲) · `test_slots` (۶) · `test_flow` (۲۵) · `test_scheduler` (۴) · `test_md_clean` (۷) ·
`test_api` (۱۰) · `test_utils` (۱۵) · `test_panel` (۷) · `test_application` (۳) → مجموع ۱۵۷.
اجرا: `python3 tests/run_all.py`.

---

### ز) تغییرات v1.0.1 — شناسه با دقیقه و قفل هر دقیقه

- `build_post_code` حالا **همیشه** `#P<YYYYMMDD>_<HHMM>` می‌سازد (دقیقه حتی اگر صفر
  باشد می‌آید): `#P20261228_1100`، و ۲:۱۵ ⇒ `#P20261228_0215`. دیگر شناسه‌ای با
  فقط ساعت تولید نمی‌شود.
- `db.post_at_slot(slot_date, slot_time, exclude_post_id=None)` — پست فعال
  (`tentative/confirmed/publishing`) در همان دقیقه را برمی‌گرداند؛ لغوشده/ناموفق
  حساب نمی‌شوند.
- در دو مسیر زمان‌بندی دستی (`pmn` از پنل ساعت/دقیقه و جریان «زمان دلخواه» در
  `inputs._handle_minute`) اگر همان دقیقه قبلاً گرفته شده باشد، ثبت انجام نمی‌شود
  و پیام هشدار `Msg.SCHED_SLOT_TAKEN` با شناسهٔ پستِ رقیب نشان داده می‌شود (در جریان
  «زمان دلخواه» فلو حفظ می‌شود تا ادمین دقیقهٔ دیگری بفرستد).
- انتساب خودکار (`find_auto_slot`) از قبل اسلات‌های اشغال‌شده را رد می‌کرد؛ با این
  تغییر دیگر هیچ مسیری دو پست در یک دقیقه نمی‌سازد، پس شناسه همیشه یکتاست و پسوند
  `-2` (که فقط یک تور ایمنی در `_unique_code` است) عملاً هرگز trigger نمی‌شود.
- تست‌های تازه: `test_utils.py` (۷ تست شکل شناسه/نرمال‌سازی)،
  `test_flow.test_same_exact_minute_is_blocked`,
  `test_flow.test_custom_minute_flow_respects_taken_slot`,
  `test_db.test_post_at_slot`.

### ح) تغییرات v1.0.2 — بازخورد تست دستی مالک

۱. **نام انیمه بولد نمی‌شود** — در متن پست: `NO_BOLD_KEYS` + `is_plain_label()` در
   `bot/services/fields.py` (نام/انیمه/عنوان/استودیو/ژانر هرگز بولد نمی‌شوند، حتی اگر
   روزی قاعده‌ای به برچسبشان بخورد). در کارت متادیتای پی‌وی هم `META_PLAIN_FIELDS`
   (`anime_name`, `genres`, `studio`) و در کارت پست جدید نام بدون بولد است.
۲. **سال انتشار و فصل انتشار هر دو بولد** — قاعدهٔ «فصل انتشار / فصل پخش / release season»
   از «فصل» جدا شد و `bold_value` گرفت؛ شمارهٔ فصل انیمه (`فصل: 2`) همچنان `bold_numbers`
   است. در کارت متادیتا هم `فصل انتشار` بولد شد.
۳. **استودیو بولد نمی‌شود** — نه در متن پست (هیچ قاعده‌ای ندارد + گارد بالا)، نه در
   کارت متادیتا.
۴. **نقطهٔ «•» تا زمان‌بندی دستی می‌ماند** — انتساب خودکار اسلات کاملاً حذف شد
   (`config.AUTO_ASSIGN_SLOT`، تاگل تنظیمات، `find_auto_slot`، کلید `auto_assign_slot`
   در `.env.example` و دیتابیس؛ کلید منسوخ در `init` پاک می‌شود تا دیتابیس فعلی هم
   تمیز بماند). پست جدید وضعیت `new` و شناسهٔ خالی دارد؛ لحظهٔ ثبت «زمان موقت» در پی‌وی
   نقطه به `#P<YYYYMMDD>_<HHMM>` تبدیل می‌شود و اگر زمان عوض شود، شناسه و نقطه با زمان
   نهایی هماهنگ می‌شوند. کارت پست جدید فقط **پیشنهاد** نزدیک‌ترین اسلات آزاد را نشان
   می‌دهد (بدون ثبت خودکار) — `find_free_slot` زنده ماند و یادآور «فراموشی زمان‌بندی» است.
۵. **رفع کرش دکمهٔ «امروز» پنل چنل تست** — `NameError: name 'MAX_BUTTON_TEXT_LENGTH' is not
   defined` در `channel_panel.build_day_view`؛ import جا افتاده بود. تست `tests/test_panel.py`
   دقیقاً همین مسیر (`cp:d:<date>`) را پوشش می‌دهد.
۶. **پاک‌سازی فنی** — رفع سه نام تعریف‌نشدهٔ دیگر (`Optional` در `handlers/settings.py` و
   `api/cli.py`)، حذف همهٔ importهای بلااستفاده (pyflakes پاک شد)، حذف متغیر بلااستفادهٔ
   `photo` در `publisher.py` و `global` بی‌اثر در `channel_panel.py`؛ متن بی‌ربط در پی‌وی
   حالا منوی اصلی را نشان می‌دهد (`handle_unknown_text` به‌عنوان fallback در
   `handle_text_input` وصل شد).

### ط) تغییرات v1.0.3 — رفع کرش راه‌اندازی

- `bot/application.py`: `filters.UpdateType.EDITED_CHANNEL_POSTS` → `EDITED_CHANNEL_POST`
  (در python-telegram-bot 22.x فقط حالت مفرد وجود دارد). این خطا موقع `build_application()`
  در همان ثانیهٔ اول اجرای `main.py` رخ می‌داد و ربات بالا نمی‌آمد.
- `main.py`: ساخت Application داخل `try/except` افتاد تا در صورت خطای مشابه، پیام واضح
  فارسی + لاگ کامل چاپ شود نه traceback خام.
- تست تازهٔ `tests/test_application.py` (۳ تست): `build_application()` واقعی با توکن
  ساختگی صدا زده می‌شود تا هر صفت/فیلتر ناموجود در نسخهٔ نصب‌شدهٔ کتابخانه همان‌جا
  لو برود؛ به‌علاوه بررسی می‌کند هندلر ویرایش پیام چنل با فیلتر `EDITED_CHANNEL_POST`
  ثبت شده باشد.

### ی) تغییرات v1.0.4 — قالب واقعی پست چنل تست (بازخورد تست دستی)

۱. **قالببندی روی قالب واقعی پست** (`bot/services/fields.py`):
   - «🧧 خلاصه داستان ( کلیک کنید )» بدون دونقطه هم شناخته میشود (`bare_quote_label`) و
     کل سطر نقل‌قول میشود؛ لینک روی «کلیک کنید» دستنخورده میماند.
   - سطر هشدار بدون برچسب («❗| این انیمه حاوی …») هم نقل‌قول میشود؛ قاعدهٔ هشدار
     `stop_at_blank` گرفت تا تا اولین خط خالی نقل‌قول شود و پاراگرافهای بعدی
     (کانال/هشتگها) قورت داده نشوند.
   - بولدها: `فصل 1`، `تعداد قسمت 12`، `زمان 24`، `رده سنی +17`، `امتیاز 8.51`،
     `سال انتشار 2026 Spring` — نام انیمه/انگلیسی/فارسی و استودیو بولد نمیشوند.
۲. **متادیتا** (`bot/services/post_parse.py`):
   - ژانر: «#درام #نظامی» ⇒ «درام، نظامی» (هشتگها و کاماها به «، » تبدیل و تکرار حذف میشود).
   - سال انتشار + فصل: «2026 Spring» ⇒ `release_year=2026` و `release_season=بهار`
     (فصل انگلیسی/فارسی به معادل فارسی نرمال میشود). فیلد «فصل انتشار» در کارت متادیتا
     نمایش داده میشود و در API هم هست.
   - نام انیمه از خط «⛩ Anime: …» برداشته میشود (کوتاهتر و دقیقتر از «نام انگلیسی»).
   - خلاصهٔ لینکدار («( کلیک کنید )») دیگر بهعنوان متن خلاصه ذخیره نمیشود.
۳. **دکمهٔ «ویرایش خلاصه داستان» حذف شد** — خلاصه از لینک ربات آپلودر میآید، پس دکمهٔ
   ویرایشش بیمعناست (`META_NO_EDIT_FIELDS`/`META_EDIT_BUTTON_FIELDS` در `views.py` و
   `META_EDITABLE_FIELDS` در `handlers/posts.py`).
۴. **دکمهٔ «انصراف» درست شد** — در `flow:cancel` حالا فلو پاک میشود، پنل به کارت متادیتا
   (حالت ویرایش) یا جزئیات پست برمیگردد، و پیام راهنما حذف میشود تا دکمهٔ بی‌اثر نماند.
۵. **باگ نمایش ساعت** — `fmt_tehran` رقم فارسی را با صفرِ لاتین ترکیب میکرد
   («۲۳:0۰»)؛ صفرگذاری قبل از فارسی‌سازی انجام میشود. `parse_utc_iso` هم ISO با
   آفست/`Z` را میپذیرد.

### ج) تغییرات v1.0.5 — شناسایی پست طبق راهنمای سبک POPAnimes (مدل ۲)

فایل راهنمای سبک کاربر (`docs/راهنمای_سبک_POPAnimes.md`) حالا در ریپو هست و مبنای
شناسایی پست چنل تست است. **مدل ۲ فعال است** (بدون باکس دانلود)؛ مدل ۱ دیگر پست
حساب نمی‌شود (فقط برای تطبیق قواعد قدیمی، نه تشخیص).

۱. **پایان بلوک نقل‌قول** (`bot/services/fields.py` → `is_quote_stop`):
   نقل‌قول خلاصه/هشدار حالا روی خط امضای کانال (`🌸 @POPAnimes`، `🏷`، `📥`، `🚩`,
   `📦`، `🎞`، `🎬`) و خط جداکننده (`ـــــ`، `━━━`) قطع می‌شود؛ قبلاً اگر خط خالی
   جا می‌افتاد، شناسه/هشتگ‌های کانال داخل نقل‌قول قورت داده می‌شدند.
   چند هشدار پیاپی (`❗| …` و `⚠️ | …`) هرکدام جدا نقل‌قول می‌شوند.
۲. **متادیتا** (`bot/services/post_parse.py`):
   - پارت داخل خط فصل («🏵 فصل: 1 - پارت 2») → `part=2`؛ خط «✨ تعداد قسمت: 13 + OVA»
     → `episodes=13` (OVA نادیده گرفته می‌شود).
   - خط فصل غیرعددی («🏵 فصل: - سینمایی» / «OVA» / «Special») → `season` همان متن
     است (دیگر خالی نمی‌شود).
   - خلاصه دیگر شناسهٔ کانال/هشتگ‌ها را قورت نمی‌دهد (`is_quote_stop` در حلقهٔ خلاصه).
   - برای مدل ۲ خط «📥 Box Download» اصلاً وجود ندارد، پس شرط تشخیص همان
     `⛩ Anime:` + برچسب‌های استاندارد است.
۳. **شناسایی (`looks_like_post`)** — خطوط باکس دانلود/فصل (`🚩 Ep 01 …`، `📦 OVAs`)،
   عنوان دسترسی سریع (`🎬 …`)، امضا و هشتگ به‌تنهایی پست حساب نمی‌شوند (تست شد).
۴. تست‌های تازه: `test_fields` +۲ (توقف نقل‌قول روی امضا؛ چند هشدار)، `test_parse` +۳
   (پارت، سینمایی، خلاصهٔ بدون قورت‌دادن امضا) → **۱۳۷ تست سبز**.

---

### چ) تغییرات v1.0.6 — تصمیم‌های نهایی شناسایی پست

۱. **مدل ۱ هم پست است** — پست دارای `📥 Box Download` هم شناسایی و خودکار قالب‌بندی
   می‌شود؛ خطوط باکس دانلود (`📥`، `🚩 Ep …`) دست‌نخورده می‌مانند (بولد/نقل‌قول
   نمی‌شوند) و وارد متادیتا هم نمی‌شوند. تست یکپارچهٔ تازه در `tests/test_flow.py`.
۲. **نقل‌قول در چنل تست** طبق دستور کاربر حفظ شد (راهنمای سبک فقط برای تشخیص پست است؛
   منع نقل‌قولِ آن مخصوص متن پست‌ساز است، نه ربات).
۳. **ژانرها بدون `#`** و یکدست (تصمیم کاربر)؛ `season` برای «- سینمایی» = «سینمایی».
۴. **پیام‌های غیرپستی** همچنان نادیده گرفته می‌شوند + دکمهٔ «ثبت به‌عنوان پست».
۵. تست‌ها: `test_flow` +۱ (مدل ۱ با باکس) → **۱۳۸ تست سبز**.

---

### ح) تغییرات v1.0.7 — قالب‌بندی قطعی و تمیزکاری مارکداون

۱. **قالب‌بندی حالا «قطعی» است** (`bot/services/fields.py` → `format_post_entities`):
   - بولد فقط روی همان بازه‌های محاسبه‌شده می‌ماند؛ هر بولد نادرستِ قبلی (مثلاً روی
     خودِ برچسب «🍀 سال انتشار:» یا کل سطر) پاک می‌شود و فقط «2026 Spring» بولد می‌ماند.
   - نقل‌قول فقط روی بلوک خلاصه/هشدار می‌ماند؛ اگر نقل‌قلی از قبل روی خط استودیو یا
     امضای کانال هم کشیده شده بود، به همان بلوک بریده می‌شود.
   - بلوک نقل‌قول روی هر سطر ایموجی‌دار (`🤝`، `🟩`، `📌`، ...) و خط خالی و خط
     جداکننده قطع می‌شود — پس دیگر «بخشی از جواب استودیو‌سازنده» داخل نقل‌قول نمی‌افتد.
   - `needs_formatting` حالا مقایسهٔ دوطرفه است (entity اضافه/کم‌شده) تا اصلاحِ entityهای
     قبلی هم اعمال شود.
۲. **تمیزکاری مارکداون خام** (`bot/services/md_clean.py`): اگر پست‌ساز متن را با
   `**...**`، `__...__`، `~~...~~`، `` `...` ``، `[متن](لینک)` یا سطرهای `> ` بفرستد ولی
   تلگرام آن را به entity تبدیل نکند، ربات نشانه‌ها را به entity تبدیل و از متن حذف
   می‌کند و بعد قالب‌بندی را روی متن تمیز اعمال می‌کند. متن تمیزشده در دیتابیس هم
   ذخیره می‌شود (`clean_post_text` در `post_flow`).
۳. **ابزار عیب‌یابی**: `python3 scripts/format_check.py <file>` پیش‌نمایش نتیجه،
   entityهای نهایی و تشخیص هر سطر را چاپ می‌کند (بدون نیاز به تلگرام).
۴. تست‌ها: `test_fields` +۴، `test_flow` +۲، `test_md_clean` تازه (۷) → **۱۵۱ تست سبز**.

---

### ط) تغییرات v1.0.8 — رفع باگ آفست UTF-16 (ریشهٔ «بولد روی حرف اشتباه»)

۱. **ریشهٔ مشکل**: آفست entity در Bot API تلگرام بر حسب «واحد UTF-16» است، ولی کد ما
   ایندکس کاراکتری پایتون حساب می‌کرد. هر ایموجی خارج از BMP (🏵، 📌، 🎭، 🟩، ⭐️، 🤝 و …)
   در UTF-16 دو واحد است ولی در پایتون یک کاراکتر؛ پس هر ایموجی قبل از هدف، آفست را
   یکی به عقب می‌برد و بولد/نقل‌قول روی جای اشتباه می‌افتاد (مثلاً «ل» از «فصل» به‌جای «5»).
۲. **تبدیل دوطرفه** (`bot/utils.py`): `py_index_to_utf16`، `utf16_index_to_py`،
   `entities_to_utf16` (برای ارسال)، `entities_from_utf16` (برای خواندن).
   - خواندن از تلگرام: `_message_text_and_entities` در `post_flow` و ثبت دستی در
     `handlers/inputs.py` حالا UTF-16 را به ایندکس پایتون تبدیل می‌کنند.
   - ارسال به تلگرام: `apply_auto_format` (ویرایش پست چنل تست)، `publish_post` و
     `send_post_preview` در `publisher` ایندکس پایتون را به UTF-16 تبدیل می‌کنند؛
     `_caption_entities` هم محدودیت کپشن را با UTF-16 حساب می‌کند.
   - دیتابیس و منطق داخلی مثل قبل با ایندکس پایتون کار می‌کنند (فقط مرز تلگرام تبدیل دارد).
۳. **تست ریگرسیون با پست واقعی چنل تست** (`Strike the Blood Final`): بررسی می‌کند
   entityهای ارسال‌شده آفست UTF-16 دارند و بعد از رمزگشایی دقیقاً روی
   `5`، `4`، `26`، `+17`، `6.90`، `2022 Winter` می‌نشینند و هیچ‌کدام روی برچسب
   (`فصل`، `سال انتشار`، `استودیو`) نیستند.
۴. `tests/fakes.py`: `py_entities()` برای رمزگشایی entityهای ارسال‌شده در تست‌ها.
۵. تست‌ها: `test_flow` +۱ و `test_utils` +۵ (تبدیل UTF-16 و مستندسازی باگ قدیمی) → **۱۵۷ تست سبز**.

---

## 🔵 محدودیت‌ها / نکات فنی

1. **متن پست در دیتابیس snapshot است ولی انتشار از چنل تست کپی می‌شود** — عمدی؛ تا آخرین
   نسخهٔ پست منتشر شود (طبق درخواست). اگر پست در چنل تست حذف شده باشد، fallback به
   snapshot اعمال می‌شود.
2. **پست باید در چنل تست باقی بماند** — چون انتشار از خودِ پیام چنل تست کپی می‌شود؛
   اگر پست چنل تست حذف شود، انتشار با متن/عکسِ ذخیره‌شده (snapshot) fallback می‌کند.
3. **شناسهٔ `#P…` فقط بعد از زمان‌بندی ساخته می‌شود** (ساعت از اسلات می‌آید)؛ تا آن
   لحظه • ساده می‌ماند. شناسه همیشه شکل `#P<YYYYMMDD>_<HHMM>` دارد و یکتاست؛
   پسوند `-2` فقط یک تور ایمنی در `_unique_code` است و با قفل هر دقیقه هرگز
   trigger نمی‌شود.
4. **اگر ادمین زمان پست تأییدشده را عوض کند، تأیید نهایی باطل می‌شود** و باید دوباره
   تأیید کند — عمدی، برای جلوگیری از انتشار تصادفی.
5. API فقط خواندنی است؛ هیچ endpoint نوشتنی وجود ندارد و دیتابیس آپلودر دست‌نخورده
   می‌ماند (جهت معکوس POPIC).
6. `.venv` در گیت نیست؛ تست‌ها و اجرا با `.venv/bin/python`.

---

## ⚪ در صف اجرا

- تست دستی کامل روی تلگرام واقعی با چنل‌های واقعی (جریان «پست → «•» → پی‌وی →
  دکمه → تأیید → انتشار»، پنل پین‌شده، ویرایش پیام چنل تست، پیام غیرانیمه).
- تطبیق نهایی endpointهای `/v1/*` با چیزی که Uploader-Bot-V2 می‌خواند (نام فیلدها و
  شکل پاسخ) — کد سمت POPFlow آماده است، فقط قرارداد باید چسبانده شود.