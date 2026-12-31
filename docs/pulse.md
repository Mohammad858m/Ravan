# Ravan Pulse · روش انتقال راوان

[فارسی](../README_FA.md) · [English](../README.md) · [Tests](testing.md)

پروفایل **۵** برای جریان‌های TCP مثل VLESS طراحی شده است. ارتباط پایه از سمت سرور خارج برقرار می‌شود. به جای اختصاص یک اتصال بین دو سرور به هر کاربر، چند اتصال پایدار TLS جریان‌های هم‌زمان را حمل می‌کنند. هر جریان شناسه، موقعیت بایت و کنترل جریان مستقل دارد.

برای قطعه‌های کوچک تا ۵۱۲ بایت، در صورت فعال بودن UDP و وجود ظرفیت، یک نسخهٔ اضافی رمزگذاری‌شده هم روی UDP بین دو سرور ارسال می‌شود. اگر نسخهٔ سریع‌تر دقیقاً از موقعیت بایت مورد انتظار شروع شود، گیرنده آن را تحویل می‌دهد. نسخهٔ بعدی روی TLS مقایسه و حذف می‌شود. اگر بخشی جا افتاده باشد، گیرنده از آن عبور نمی‌کند. تنها مسیر TLS مجاز به باز کردن جریان و انتخاب پورت است.

مثلاً اگر گیرنده ۱۰۰۰ بایت اول را تحویل داده و قطعه‌ای ۸۰ بایتی از موقعیت ۱۰۰۰ برسد، می‌تواند همان لحظه آن را تحویل دهد. اگر اول قطعهٔ موقعیت ۱۰۸۰ برسد، نسخهٔ UDP آن کنار گذاشته می‌شود و داده از مسیر مطمئن می‌رسد.

## فعال‌سازی

- نصب تازه روی داخل را با گزینهٔ ۱ شروع کنید و در پرسش Profile عدد ۵ را بزنید. برای شروع ۴ اتصال پایدار کافی است. روی خارج گزینهٔ ۲ را بزنید و لینک داخل را وارد کنید.
- در نصب قبلی روی **هر دو سرور** از پوشهٔ پروژه نسخه را به‌روز کنید. سپس در هر دو منو گزینهٔ **۱۰**، پروفایل **۵** و تعداد اتصال یکسان را وارد کنید. تأیید نهایی موجب ری‌استارت و قطع اتصال‌های موجود می‌شود. برای بازگشت، همین مراحل را با پروفایل قبلی تکرار کنید.
- پورت تونل روی سرور داخل باید TCP و UDP را از خارج بپذیرد. این پروفایل روی پورت‌های عمومی انتخاب‌شده هم UDP را فعال می‌کند. اگر فقط TCP عمومی لازم دارید، UDP عمومی را در فایروال ببندید و UDP پورت تونل را برای سرور خارج باز بگذارید.
- هیچ تغییری در کلاینت یا تنظیمات رمزنگاری اینباند لازم نیست. بسته‌های بازی داخل یک جریان رمزگذاری‌شده از دید تونل قابل تشخیص نیستند. تصمیم ارسال بر اساس اندازهٔ قطعهٔ خوانده‌شده است.

```bash
git pull --ff-only
sudo bash install.sh
```

در گزینهٔ ۳ مقدار `trunks` باید به تعداد اتصال‌های انتخابی نزدیک شود. `active_tcp` تعداد جریان‌ها را نشان می‌دهد. وقتی شمارندهٔ `pulse_early` بالا می‌رود، بخشی از داده واقعاً از طریق UDP زودتر تحویل داده شده است. این شمارنده به‌تنهایی کاهش پینگ بازی را اثبات نمی‌کند.

## How the wire format works

```mermaid
sequenceDiagram
  participant E as Entry
  participant K as Kharej
  participant X as Inbound
  K->>E: Persistent TLS trunks and authenticated UDP association
  E->>K: TLS OPEN with stream ID and mapped port
  K->>X: Connect to loopback destination
  par Small stream fragment
    E-->>K: Encrypted UDP copy with ID and byte offset
  and Reliable delivery
    E->>K: TLS DATA with identical ID, offset and bytes
  end
  K->>X: Write contiguous bytes once
  K->>E: Credit after reliable receipt and local drain
```

Each reverse trunk uses TLS 1.3 and the paired certificate pin. The authenticated greeting selects the Pulse framing protocol. A 19-byte header carries the command, stream ID, byte offset or public port, and length. OPEN, DATA, ACK, FIN, RESET and heartbeat records use TLS. Each direction maintains independent byte positions. The UDP association is established by the dialer and shared with native UDP forwarding.

| Control | Limit |
|---|---|
| Active streams | 128 per trunk, 512 total per node |
| TLS payload per frame | 32 KiB |
| Flow-control window | 512 KiB per stream and direction |
| Unconfirmed early bytes | 8 KiB per stream and direction |
| Optional UDP copy | Up to 512 bytes, 128 KiB/s budget per sending node, 32 KiB burst |
| Heartbeat | Every 2 seconds on each trunk |

A UDP copy cannot open a backend socket. Unknown streams, duplicates, gaps and oversized copies are discarded. An early write must match the later reliable data. A mismatch closes the stream. TLS acknowledgment credit advances only after reliable receipt and local drain. A blocked receiver can still cause delays on a shared trunk. Trunk failure closes its streams, and the dialer reconnects for new ones. Complete UDP loss leaves the reliable path functional.

`pulse_copies` counts extra sends. `pulse_early` counts fragments delivered before the reliable copy. `pulse_ignored` includes late, out-of-order and unavailable-stream copies. `pulse_budget_skip` counts skipped sends due to the bandwidth limit. These are directional counters on each node.

## Evidence and limits

Run `python3 test_pulse.py /absolute/path/to/v2ray` in an isolated test environment. The test holds TLS reads at the receiving end, verifies an early echo, then resumes TLS reads and checks that the next echo contains no duplicate. It also removes a prefix copy to verify ordering, exercises 32 streams on two trunks, transfers eight concurrent 1 MiB payloads, tests complete UDP loss and recovery, and uses V2Ray Shadowsocks and VLESS endpoints. The VLESS test uses unencrypted loopback endpoints only. Keep real client-to-inbound security enabled.

These results demonstrate transport behavior on loopback. The two transports may share a bottleneck. Sending extra copies may hurt performance on congested links. Processing overhead and TCP head-of-line blocking can outweigh any latency benefit. Compare with another profile on the same real route before production use. The protocol is experimental and has not been independently audited.
