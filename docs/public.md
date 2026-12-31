# Public HTTPS console · پنل عمومی راوان

**Each host has its own URL and admin key.** Set this up only on the hosts you want to manage over the internet. The [temporary SSH console](console.md) remains available separately.

## Enable

From your existing Ravan checkout, update the files and select **13 · Public panel** in the installer menu.

```bash
git pull --ff-only
sudo bash install.sh
```

1. Enter this host's public IPv4. If behind NAT, route both TCP 80 and the chosen panel port to this server. Keep the same panel port externally and internally.
2. Choose an unused TCP port from 1024 to 65535 except 9380. Press Enter for 9443. Keep it separate from the tunnel, inbound, SSH and 3x-ui ports. Restrict access to your own IP in both firewalls if possible. Ravan leaves firewall rules unchanged.
3. Ensure inbound **TCP 80** reaches the server for issuance and every renewal. If free, press Enter at the webroot prompt. Otherwise enter the absolute document root of the web server serving `http://IP/.well-known/acme-challenge/`. If another non-HTTP service owns port 80, keep using option 11 until you have a working HTTP validation route.
4. Review the [subscriber agreement](https://letsencrypt.org/repository/). Confirm with `y` to install Certbot and aiohttp in a dedicated virtual environment and request a [short-lived IP certificate](https://letsencrypt.org/2026/03/11/shorter-certs-certbot/). Your IP appears in public certificate logs. Setup needs access to PyPI and the CA, plus apt if Python venv support is missing.
5. Open the printed `https://IP:PORT/RANDOM_PATH/` including its path. Enter the **admin key** separately. Never bypass a browser certificate warning. The installer checks HTTPS locally. Test external access from a trusted device.

## Controls

| Command | Effect |
| --- | --- |
| `sudo ravan public` | First setup or management menu |
| `sudo ravan public show` | Check local HTTPS and print the URL and key in a private terminal |
| `sudo ravan public rotate` | Replace both the path and the key and reload the active gateway |
| `sudo ravan public port` | Prompt for a different port. Adjust your firewall separately |
| `sudo ravan public off` | Stop and disable the gateway and renewal timer. Keep configuration |
| `sudo ravan public on` | Check certificate renewal, enable the timer and start the gateway |

The service starts at boot. Closing the browser or SSH session leaves it running. Signing out clears the key from the page. Rotate immediately if the key or link is shared. The path can appear in browser history. Anyone with the URL and key can manage local tunnels and retrieve private pairing links. Neither the URL nor the key belongs in a public issue.

## Operations

- The unprivileged gateway listens on all IPv4 interfaces. The configured IP and port must match the browser Host. Requests use a separate bearer key checked by a socket-activated local controller. The login key is stored under `/etc/ravan-public` and never embedded in the URL. Leave the `ravan-admin` group empty of regular users.
- The renewal timer checks twice daily. A changed certificate triggers a gateway restart only. Use `sudo systemctl status ravan-public ravan-admin.socket ravan-renew.timer` and `sudo journalctl -u ravan-renew -u ravan-public -u ravan-admin -n 50` to troubleshoot. Check HTTP routing and system time if issuance fails. Never send unredacted logs or credentials.
- To apply future console updates, reinstall, exit the menu, then run `sudo systemctl try-restart ravan-admin.service ravan-public.service`. To update dependencies use `sudo /opt/ravan-public-env/bin/python -m pip install --upgrade 'aiohttp>=3.13,<4' 'certbot>=5.4,<6'` before the restart.
- For removal run `sudo ravan public off` first. Review and retire the private credentials and ACME state under `/etc/ravan-public`, `/var/lib/ravan-acme` and `/var/log/ravan-acme`, the environment at `/opt/ravan-public-env` and the dedicated group. See [uninstall](design.md#update-and-remove) for service files.
- Local tests use `python3 -m unittest test_menu test_panel test_public` with OpenSSL and aiohttp installed. HTTPS is tested on loopback with a temporary trusted test certificate. The tests simulate service management, renewal and the local controller connection. Real Linux systemd activation, CA issuance and external routing still need verification.

## راه‌اندازی فارسی

در منوی نصب گزینهٔ **۱۳** را انتخاب کنید. آی‌پی عمومی همین سرور و یک پورت آزاد را بدهید. پورت پیش‌فرض پنل ۹۴۴۳ است. دسترسی به این پورت را در فایروال تا حد امکان به آی‌پی خودتان محدود کنید. پورت TCP ۸۰ باید برای اعتبارسنجی و تمدید از اینترنت قابل دسترسی باشد. اگر آزاد است برای webroot فقط Enter بزنید. اگر وب‌سرور دارید، مسیر پوشه‌ای را بدهید که فایل‌های چالش را برای همین آی‌پی ارائه می‌دهد. راوان تنظیمات فایروال را تغییر نمی‌دهد.

پس از تأیید شرایط، آدرس کامل و کلید ورود جداگانه چاپ می‌شوند. در مرورگر آدرس کامل را باز کنید و کلید را وارد کنید. در صورت هشدار گواهی وارد نشوید. برای مشاهدهٔ دوباره `sudo ravan public show` و برای تعویض آدرس و کلید `sudo ravan public rotate` را اجرا کنید. با `sudo ravan public off` پنل عمومی و تمدید خودکار متوقف می‌شوند و تونل‌ها به کار ادامه می‌دهند.
