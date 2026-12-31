# تست و عیب‌یابی | Testing

[راهنمای Smart و تست گوشی](console.md) · [آموزش فارسی](../README_FA.md)

## آزمایش Pulse

در این پروفایل به جای تعداد اتصال آماده، `trunks` و `active_tcp` را بررسی کنید. اگر `trunks` صفر است، نسخه و پروفایل دو سمت را تطبیق دهید. تفسیر شمارنده‌ها و روش تست در [راهنمای Pulse](pulse.md) آمده است.

```bash
python3 test_menu.py
python3 test_pulse.py /absolute/path/to/v2ray
```

The Pulse tests passed on Windows loopback with Python 3.13 and V2Fly 5.53.0. They covered VLESS over TCP, Shadowsocks over TCP and UDP, duplicate suppression, interrupted UDP, missing prefix copies and 32 streams on two trunks. Profile switch and rollback were checked with mocked systemd calls. Live Linux deployment of Pulse is still unverified.

## روی دو سرور

بعد از فعال شدن هر دو سمت، روی داخل از گزینهٔ ۳ استفاده کنید یا این دستورات را اجرا کنید.

```bash
sudo systemctl is-active ravan
sudo journalctl -u ravan -n 12 --no-pager -o cat
```

| فیلد | معنی |
|---|---|
| `warm` | تعداد اتصال‌های TCP آماده در سمت داخل، هنگام بیکاری باید به مقدار انتخابی برسد |
| `active_tcp` | جریان TCP جاری |
| `errors` | خطاهای تجمعی TCP یا اتصال مجدد از زمان شروع فرایند |
| `udp_flows` | تعداد نگاشت‌های UDP، با حذف پس از ۱۲۰ ثانیه بیکاری |
| `game_path` | مسیر اصلی UDP، پشتیبان TLS یا قطع بودن کنترل بازی |
| `udp`، `tls` | کیفیت رفت‌وبرگشت بین دو سرور در پروفایل‌های دارای UDP |
| `p50_ms`، `p95_ms` | میانه و صدک ۹۵ تأخیر نمونه‌های پاسخ‌داده‌شده |
| `loss_pct` | سهم پاسخ‌هایی که تا زمان بررسی مهلت نرسیده‌اند |
| `jitter_ms` | میانگین اختلاف مطلق تأخیر دو پاسخ موفق متوالی |
| `raced`، `duplicate` | تعداد ارسال دوگانه و نسخهٔ تکراری یا قدیمی کنارگذاشته‌شده |
| `busy_drop` | حذف بسته برای جلوگیری از انباشته شدن صف پشتیبان |

پروب‌ها تقریباً هر ۴۰۰ میلی‌ثانیه ارسال می‌شوند. پنجرهٔ محاسبه حداکثر ۶۰ نتیجه است. پاسخ دیرتر از حدود ۸۰۰ میلی‌ثانیه ممکن است افت محسوب شود. اگر UDP اصلاً به داخل نرسد، روی داخل ممکن است هیچ نمونهٔ UDP ثبت نشود. سمت خارج را هم ببینید. لاگ هر پنج ثانیه به‌روز می‌شود.

## مقایسهٔ واقعی سرعت و پینگ

- با همان دو سرور، همان کلاینت، همان اینباند و همان سرور بازی تست کنید. هر بار فقط یکی از تونل‌ها را روی پورت عمومی فعال کنید. برای آزمایش بدون قطع سرویس از دو پورت مجزا استفاده کنید.
- یک دقیقه بیکار و سه دقیقه زیر بار دانلود یک فایل ثابت از یک مقصد مجاز تست کنید. سرعت را از بایت‌های دریافتی تقسیم بر زمان اندازه بگیرید. سرعت تقریبی مگابیت بر ثانیه برابر حجم به بایت ضربدر هشت تقسیم بر زمان به ثانیه و سپس یک میلیون است.
- هم‌زمان پینگ داخل بازی، افت، قطع ارتباط، مصرف CPU و پهنای باند هر دو ماشین را ثبت کنید. تست هر پروفایل را سه بار و در ساعت‌های مشابه تکرار کنید. اگر Game تحت بار صدک ۹۵ بالاتری دارد، Auto یا Speed را امتحان کنید.
- عددهای لاگ فقط بین دو سرورند. اتصال کاربر به داخل و مسیر خارج تا بازی هم به تأخیر کل اضافه می‌شوند.

| نشانه | بررسی |
|---|---|
| سرویس فعال است ولی `warm=0` می‌ماند | آدرس داخل، پورت تونل TCP، قواعد دیتاسنتر، یکسان بودن لینک و سرویس خارج |
| `game_path=tls` می‌ماند | UDP پورت تونل در هر دو جهت و بازگشت NAT را بررسی کنید |
| `warm` مثبت است ولی کاربر وصل نمی‌شود | پورت عمومی، فوروارد مقصد، وضعیت اینباند، احراز هویت و نام سرور TLS |
| بازی وصل است ولی `udp_flows=0` است | نوع انتقال واقعی کلاینت و قابلیت UDP اینباند را بررسی کنید |
| پورت اشغال است | با `sudo ss -lntup` سرویس را شناسایی و پورت دیگری انتخاب کنید |
| سرویس راه نمی‌افتد | `sudo journalctl -u ravan -b -n 50 --no-pager` و وضعیت بسته‌های پایتون و systemd را ببینید |

## Reproduce the isolated test

Run on Linux with Python 3.10+, python3-cryptography, OpenSSL, iproute2 and util-linux. No production addresses or keys are required. The second form enables a real V2Ray core test with ephemeral credentials.

```bash
unshare -Urn sh -ec 'ip link set lo up; python3 test_local.py'
unshare -Urn sh -ec 'ip link set lo up; python3 test_local.py /absolute/path/to/v2ray'
```

On hosts that disable unprivileged namespaces use an isolated test VM. The test binds only loopback addresses. A failure exits nonzero. Avoid Python optimization flags that disable assertions.

| Scenario | Local outcome |
|---|---|
| 16 MiB TCP echo with byte comparisons and half-close | Passed |
| 24 simultaneous UDP flows, four warm TCP sockets | Four remained ready |
| Duplicate suppression and 1300-byte payload fallback | Passed |
| Deliberately suppress UDP traffic, restore it, reuse the original TCP stream and UDP mapping | Passed in Game profile |
| V2Fly 5.53.0 Shadowsocks client and inbound, TCP and UDP | Passed |

The original Game checks ran on one Linux kernel under WSL2. The test intentionally drops traffic, so its final loss percentage is not a baseline. No comparison on public links, full 3x-ui installation, or live two-host systemd rollout has been performed.
