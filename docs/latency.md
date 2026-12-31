# Latency · profile 7

[راهنمای فارسی](#راهنمای-فارسی) · [Console](console.md) · [3x-ui](3x-ui.md)

## Activate on two hosts

Record a baseline before changing profiles. Keep the current profile number and pool size for rollback. Update both checkouts before switching. Run these commands on **each** server from the Ravan checkout.

```bash
git pull --ff-only
sudo bash install.sh </dev/null
sudo systemctl try-restart ravan-admin.service ravan-public.service
sudo ravan
```

For the primary pair choose **10 Change profile → 7 Latency → 4 connections → y** on both hosts. A restart disconnects active clients. Until both endpoints use the new protocol the tunnel cannot forward TCP. For named pairs use **Edit** on each console. Keep the current ports, inbound, authentication and client links. Use the same TCP and UDP firewall rules as Smart. No additional host or public port is required when upgrading from Game or Smart. For a TCP-only deployment, check UDP mappings before enabling this profile.

Confirm four live trunks on both sides. Reload the browser after updating the public panel. Use `sudo ravan latency` on the Iran server or option **12** while starting fresh TCP requests. For rollback, select the previous profile and pool on both nodes. Current configurations, pairing keys and public panel credentials are retained.

## What changes

- **Connection selection.** Several independently established reverse TLS connections share the same two hosts. A new stream chooses a connection by smoothed RTT, late probes, variability, pending writes and active stream count. Parallel connections can share the same network bottleneck. No extra provider, physical route or IP is assumed.
- **Short traffic.** A per-connection scheduler admits one pending payload per stream. It prioritizes writes up to 1,536 bytes, serving a waiting bulk frame after eight priority frames. Bulk frames are capped at 16 KiB. The heuristic sees byte lengths and does not identify game applications. One stream's byte order remains fixed.
- **Bounded queues.** The TLS transport uses 32/8 KiB watermarks and [Linux TCP_NOTSENT_LOWAT](https://docs.kernel.org/networking/ip-sysctl.html#tcp-notsent-lowat) where available. These limits affect local sending. Queues at the ISP and phone are outside Ravan's control. Small buffers and scheduling can reduce peak throughput or increase CPU use.
- **Alternate delivery.** Small reads up to 512 bytes can race reliable delivery over authenticated UDP. When that copy path is unavailable or disfavored, a different TLS connection can carry a copy if its score is more than five points better. Copies cannot open a stream. Only the next expected bytes can be delivered early and the original must still arrive in order. Loss of a primary TLS connection terminates its streams. Other connections continue serving new requests.
- **Native UDP.** Datagrams up to 384 bytes can race on UDP and a dedicated TLS fallback. The first valid copy wins. The profile budgets extra native copies and TCP shadow copies separately, each at 128 KiB/s with a 32 KiB burst per direction. It cannot turn an encrypted TCP stream from a client into native game UDP.

## Measure the result

Run the same test on the same phone, network, URL and game region before and after activation. Take at least five successful Real Delay measurements per run, then repeat during a download. Track failures separately. Prefer twenty or more samples for p95. Compare the in-game RTT during actual play separately. Toggle back and repeat to check whether network conditions changed. Keep the old profile if the phone results or reliability worsen.

The panel reports queue and first-response p50 or p95 over at most 512 observations from the latest minute. The entry timer starts at the first client payload and ends at the first response at the entry. Kharej measures the local inbound's first response. These are separate populations. A protocol handshake can be the first response. Neither timer measures an entire proxied HTTP request. Client RTT is a Linux TCP estimate on Iran. The TLS range is a live snapshot. Priority and selection counters are cumulative since startup. The phone measurements are entered manually and stay in the browser tab.

## Reproduce the loopback benchmark

```bash
python3 -m unittest test_latency test_menu test_panel test_public
python3 bench_latency.py
TEST_PROFILE=latency TEST_XRAY_CORE=/path/to/xray python3 test_pulse.py /path/to/v2ray
```

Use an isolated test environment with Python 3.10+, cryptography, aiohttp and OpenSSL. The benchmark runs both profiles with a single reverse TLS connection and a simulated 2,000,000 byte/s FIFO on the return leg. Four 2 MiB echo transfers compete with 32 sequential 1 KiB echo probes after ten idle probes. Each probe is larger than the copy threshold. There is no simulated WAN delay. Windows timer granularity affects this test.

| Windows loopback, three runs | Smart | Latency |
|---|---:|---:|
| Loaded median, ms | 68.5 / 68.3 / 68.7 | 32.8 / 34.4 / 33.4 |
| Loaded p95, ms | 82.5 / 83.5 / 83.7 | 49.9 / 51.7 / 35.6 |
| Idle median, ms | 15.4 / 8.0 / 15.4 | 14.6 / 14.3 / 16.3 |
| Total transfer time, s | 4.47 / 4.43 / 4.44 | 4.37 / 4.40 / 4.37 |

The simulated bottleneck showed shorter waits under load and no consistent idle benefit. It does not predict v2rayNG latency or establish superiority over the Game profile. Verify the deployment on Linux and on the actual network.

## راهنمای فارسی

۱. روی همان اینترنت و گوشی، با آدرس تست یکسان، قبل از تغییر پروفایل چند بار Real Delay بگیرید. یک نوبت در حالت عادی و یک نوبت هم هنگام دانلود انجام دهید. پینگ خود بازی را با همان منطقهٔ بازی جدا ثبت کنید.

۲. دستورهای ابتدای صفحه را در پوشهٔ راوان روی هر دو سرور اجرا کنید. برای تونل اصلی گزینهٔ ۱۰، سپس پروفایل ۷ و تعداد اتصال ۴ را انتخاب کنید. روی هر دو سرور با `y` تأیید کنید. هنگام تغییر، اتصال کاربران قطع می‌شود. تونل‌های نام‌دار را از بخش ویرایش پنل تغییر دهید.

۳. در پنل هر دو سمت باید چهار اتصال پایدار دیده شود. عدد اولین پاسخ داخل، فاصلهٔ رسیدن اولین دادهٔ کاربر به داخل تا اولین پاسخ برگشتی است. روی خارج، زمان پاسخ اینباند محلی اندازه‌گیری می‌شود. این اعداد به تنهایی پینگ گوشی را نشان نمی‌دهند. برای زمان انتظار صف، صدک ۹۵ را هنگام دانلود بررسی کنید.

۴. آزمایش گوشی و بازی را تکرار کنید. در صورت افت کیفیت، همان پروفایل و تعداد اتصال قبلی را روی هر دو سرور برگردانید. اعداد جدول بالا حاصل شبیه‌سازی ازدحام روی یک رایانه‌اند. مسیر فیزیکی بین دو دیتاسنتر با عوض کردن پروفایل کوتاه نمی‌شود.
