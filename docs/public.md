# Public HTTPS console · پنل عمومی راوان

**Each host has its own URL and admin key.** Set this up only on the hosts you want to manage over the internet. The [temporary SSH console](console.md) remains available separately.

## Enable

From your existing Ravan checkout, update the files and select **13 · Public panel** in the installer menu.

```bash
git pull --ff-only
sudo bash install.sh
```

1. Enter the public IPv4 of this server and an unused TCP port from 1024 to 65535 except 9380 (default 9443). Allow just that panel port from trusted addresses. Behind NAT, map it to the same internal port. Ravan leaves firewall rules unchanged.
2. Confirm with `y`. New installations use a local self-signed server certificate with the IP in its subject alternative name. No webroot, Certbot, public CA or port 80 is required. Setup installs aiohttp in a dedicated environment and needs package access to PyPI and possibly apt.
3. Open the printed `https://IP:PORT/RANDOM_PATH/`. Browsers do not automatically trust self-signed certificates. Inspect the certificate and compare its **entire SHA-256 fingerprint** with the value shown in your authenticated SSH terminal. Only sign in after verifying a match. If you cannot verify it, use option 11 instead. Do not disable system-wide certificate verification.
4. Enter the separate admin key. The local startup check verifies the certificate against the locally generated copy and the configured IP. Test outside access from a trusted device.

### Upgrading

If your earlier setup stopped at “TCP 80 busy”, just run option **13** after upgrading. Existing working 0.4 panels keep their CA certificates and previous HTTP renewal requirements. To explicitly switch one to local issuance, run `sudo ravan public selfsigned` and confirm. The URL and login key are retained. Verify the new fingerprint before logging in. Old Certbot state stays on disk but the Ravan timer stops calling it for this panel.

## Controls

| Command | Effect |
| --- | --- |
| `sudo ravan public` | First setup or management menu |
| `sudo ravan public show` | Check local HTTPS and print the URL, fingerprint (self-signed mode) and key in a private terminal |
| `sudo ravan public rotate` | Replace both the path and the key and reload the active gateway |
| `sudo ravan public port` | Prompt for a different port. Adjust your firewall separately |
| `sudo ravan public off` | Stop and disable the gateway and renewal timer. Keep configuration |
| `sudo ravan public on` | Check certificate renewal, enable the timer and start the gateway |

The service starts at boot. Closing the browser or SSH session leaves it running. Signing out clears the key from the page. Rotate immediately if the key or link is shared. The path can appear in browser history. Anyone with the URL and key can manage local tunnels and retrieve private pairing links. Neither the URL nor the key belongs in a public issue.

## Operations

- The unprivileged gateway listens on all IPv4 interfaces. The configured IP and port must match the browser Host. Requests use a separate bearer key checked by a socket-activated local controller. The login key is stored under `/etc/ravan-public` and never embedded in the URL. Leave the `ravan-admin` group empty of regular users.
- The timer checks twice daily. A local certificate is valid for 365 days and replaced within 14 days of expiry. Verify the new fingerprint with `sudo ravan public show` after replacement. A changed certificate triggers a gateway restart only. Use `sudo systemctl status ravan-public ravan-admin.socket ravan-renew.timer` and `sudo journalctl -u ravan-renew -u ravan-public -u ravan-admin -n 50` to troubleshoot. Check system time and the OpenSSL log output if local issuance fails. Never send unredacted logs or credentials.
- To apply future console updates, reinstall, exit the menu, then run `sudo systemctl try-restart ravan-admin.service ravan-public.service`. To update dependencies use `sudo /opt/ravan-public-env/bin/python -m pip install --upgrade 'aiohttp>=3.13,<4'` before the restart.
- For removal run `sudo ravan public off` first. Review and retire the private credentials and any legacy ACME state under `/etc/ravan-public`, `/var/lib/ravan-acme` and `/var/log/ravan-acme`, the environment at `/opt/ravan-public-env` and the dedicated group. See [uninstall](design.md#update-and-remove) for service files.
- Local tests use `python3 -m unittest test_menu test_panel test_public` with OpenSSL and aiohttp installed. HTTPS is tested on loopback with a temporary trusted test certificate. The tests simulate service management, renewal and the local controller connection. Real Linux systemd activation and external routing still need verification.

## راه‌اندازی فارسی

بعد از ارتقا، گزینهٔ **۱۳** را بزنید. آی‌پی عمومی سرور و پورت دلخواه را وارد کنید و با `y` تأیید کنید. اگر قبلاً خطای اشغال پورت ۸۰ داشتید، همین مراحل کافی است. گواهی خودامضا روی خود سرور ساخته می‌شود. پورت ۸۰، دامنه و مسیر وب‌سرور لازم نیست. فقط دسترسی به پورت انتخابی را ترجیحاً برای آی‌پی‌های مطمئن باز کنید.

خودامضا بودن گواهی باعث می‌شود مرورگر به‌صورت پیش‌فرض به آن اعتماد نکند. قبل از ورود، کل اثر انگشت SHA-256 گواهی مرورگر را با مقدار نمایش‌داده‌شده در نشست SSH مطمئن مقایسه کنید. اگر نتوانستید تأییدش کنید، کلید ورود را وارد نکنید. با `sudo ravan public show` آدرس، اثر انگشت و کلید را ببینید. اثر انگشت با تمدید گواهی عوض می‌شود.

فقط اگر پنل عمومی قدیمی از قبل فعال است و گواهی معتبر دارد، برای تغییر به گواهی خودامضا از `sudo ravan public selfsigned` استفاده کنید. تغییر گواهی پنل به تنظیمات ثنایی، کلاینت یا گواهی تونل دست نمی‌زند. [راهنمای تنظیم کلاینت](3x-ui.md)
