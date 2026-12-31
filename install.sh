#!/usr/bin/env bash
set -euo pipefail
[[ $EUID == 0 ]] || { echo "Run sudo bash install.sh"; exit 1; }
cd -- "$(dirname -- "$0")"
[[ -d /run/systemd/system ]] || { echo "A running systemd host is required"; exit 1; }
if ! command -v openssl >/dev/null || ! /usr/bin/python3 -c 'from cryptography.hazmat.primitives.ciphers.aead import AESGCM' 2>/dev/null; then
    command -v apt-get >/dev/null || { echo "Install openssl, python3 and python3-cryptography first"; exit 1; }
    apt-get update
    apt-get install -y --no-install-recommends openssl python3 python3-cryptography
fi
/usr/bin/python3 -c 'import sys; assert sys.version_info >= (3,10), "Python 3.10 or newer required"'
if ! id -u ravan-tunnel >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin ravan-tunnel
elif [[ "$(id -gn ravan-tunnel)" != ravan-tunnel || "$(id -u ravan-tunnel)" == 0 || "$(getent passwd ravan-tunnel | cut -d: -f7)" != /usr/sbin/nologin ]]; then
    echo 'Existing account conflict. Aborting.'
    exit 1
fi
install -d -m 755 /opt/ravan
install -d -m 700 /etc/ravan
install -m 644 game.py pulse.py ravan.py monitor.py latency.py menu.py public_panel.py gateway.py panel.py panel.html panel.css panel.js /opt/ravan/
install -m 644 geist.woff2 geist-mono.woff2 geist-LICENSE.txt geist-mono-LICENSE.txt /opt/ravan/
install -m 644 ravan.service /etc/systemd/system/ravan.service
install -m 644 ravan@.service /etc/systemd/system/ravan@.service
install -d -m 700 /etc/ravan-pairs /etc/ravan-public
install -m 644 ravan-public.service ravan-admin.socket ravan-admin.service ravan-renew.timer ravan-renew.service /etc/systemd/system/
printf '%s\n' '#!/bin/sh' 'exec /usr/bin/python3 -E -s /opt/ravan/menu.py "$@"' > /usr/local/bin/ravan
chmod 755 /usr/local/bin/ravan
systemctl daemon-reload
echo 'Ravan installed. Run sudo ravan to manage the tunnel. Existing services were not restarted.'
if [[ -t 0 ]]; then
    exec /usr/local/bin/ravan
fi
