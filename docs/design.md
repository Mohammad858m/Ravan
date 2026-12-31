# Architecture and operations

Ravan is an IPv4 reverse forwarder. Each service runs one pair. The [console](console.md) manages multiple instances. It has no destination specified by the public client. Every request must match a configured port on Kharej and the backend is always IPv4 loopback.

## Data paths

[Pulse](pulse.md) uses multiplexed persistent trunks with ordered UDP copies. Steps 1–2 below describe the other four profiles. The UDP association is common to all UDP-enabled modes.

1. Kharej opens the configured number of TLS 1.3 sockets to Iran, verifies the exact DER certificate SHA-256 pin, then sends the role and a random 32-byte pairing secret inside TLS.
2. Iran assigns one ready socket to each incoming TCP stream and sends a two-byte public port. The dialer connects to the matching loopback port and replenishes the pool. Length-prefixed chunks support independent half-closes. Connections are not multiplexed together.
3. UDP-enabled profiles maintain an extra reverse TLS connection. At session creation Iran generates two fresh 256-bit AES-GCM keys and delivers them over this authenticated connection. Each direction has its own monotonically increasing 96-bit nonce sequence. Authenticated datagrams teach Iran the peer address. The Kharej host initiates UDP.
4. Each UDP flow carries a random 64-bit identifier and sequence numbers. Kharej keeps one connected loopback socket per active flow. A 256-position receive window discards duplicates and very late copies. Packets are never held waiting for an earlier copy.
5. The TLS backup shares no connections with forwarded TCP downloads. UDP loss alone does not require restarting either process. The two transports may traverse exactly the same route. A complete link outage or service restart can still interrupt clients.

## Profiles and limits

| Profile | Healthy path | On loss |
|---|---|---|
| [Pulse](pulse.md) | Shared TLS trunks and optional UDP copies of small TCP fragments | Ordered TLS fallback |
| TCP | One warm connection per stream | Refill the pool for new streams |
| Auto | Native UDP for payloads up to 1250 bytes | Duplicate small packets if any of the last six UDP samples timed out or their RTT spread exceeds 25 ms |
| Game | Race payloads up to 384 bytes | First copy wins. Larger payloads follow the primary lane |
| Speed | No planned duplication | Use the backup if the primary is unavailable |

Two successive successful probes enable native UDP. Two successive misses mark it unavailable. Larger packets above 1250 bytes use the backup, up to 65,000 bytes. The TLS control session is required for both lanes. A congested backup can delay packets. There is no latency guarantee or multipath routing requirement.

For profiles 1–4 the process limits are 2,048 UDP flows, 2,048 active TCP streams per side, 256 queued incoming TCP requests, a 3-second ready-socket wait and 120-second idle expiry for UDP. A half-closed TCP stream can drain for up to 60 seconds. Python event-loop and crypto overhead can limit throughput. Tune against CPU measurements. This preview has no per-source flood protection. Restrict ingress at the host or provider. Never forward an unauthenticated management or amplification service.

## Credentials and trust

- Only import a link you generated on your own Iran node. Anyone with the link can impersonate the dialer. The link is encoded, not encrypted. Never use it as a client subscription. Rotate by removing both pair configurations and pairing again.
- The private certificate key stays in `/etc/ravan/key.pem` on Iran. Kharej uses pin verification instead of a public CA chain. The pin has no automatic renewal. The same service definition uses harmless placeholder files on the dialer.
- The installer creates a dedicated account and installs code under `/opt/ravan`. The root menu writes configuration to `/etc/ravan` with restricted permissions. The unit uses [systemd credentials](https://man7.org/linux/man-pages/man5/systemd.exec.5.html) and retains permission to bind privileged ports.
- The protocol uses standard library TLS and the [cryptography AESGCM implementation](https://cryptography.io/en/latest/hazmat/primitives/aead/). The custom framing and session design have not undergone an independent security audit. Preserve client-to-inbound authentication and encryption. Treat both hosts as trusted.
- Report security issues privately to the repository owner. Never attach live credentials to public issues.

## Update and remove

Review changes on both hosts before updating. Save a root-only copy of `/etc/ravan`. From your original checkout run `git pull --ff-only` and `sudo bash install.sh`. Leave the menu and restart both services during a maintenance window with `sudo systemctl restart ravan`. A restart interrupts active connections. Using a known earlier Git revision with the matching configuration reverses an upgrade.

For a public installation, see [panel shutdown and data locations](public.md) before uninstalling. First remove each named pair in the web console on both servers, stop the panel (`sudo ravan public off` for HTTPS), then retire the primary pair. To unpair, choose 9 and type `REMOVE` on each machine. This stops and disables that node and deletes its configuration and keys. To uninstall after unpairing, remove only the Ravan-owned files listed below. Keep any account or paths you have independently reused.

```bash
sudo rm -f /etc/systemd/system/ravan@.service /etc/systemd/system/ravan.service /usr/local/bin/ravan
sudo rm -f /opt/ravan/menu.py /opt/ravan/pulse.py /opt/ravan/game.py /opt/ravan/ravan.py
sudo rm -f /opt/ravan/latency.py /opt/ravan/monitor.py /opt/ravan/panel.py /opt/ravan/panel.html /opt/ravan/panel.css /opt/ravan/panel.js
sudo rm -f /opt/ravan/geist.woff2 /opt/ravan/geist-mono.woff2 /opt/ravan/geist-LICENSE.txt /opt/ravan/geist-mono-LICENSE.txt
sudo rm -f /opt/ravan/public_panel.py /opt/ravan/gateway.py
sudo rm -f /etc/systemd/system/ravan-public.service /etc/systemd/system/ravan-admin.service /etc/systemd/system/ravan-admin.socket
sudo rm -f /etc/systemd/system/ravan-renew.service /etc/systemd/system/ravan-renew.timer
sudo rm -f /etc/ravan/language
sudo rmdir /opt/ravan /etc/ravan /etc/ravan-pairs
sudo systemctl daemon-reload
sudo userdel ravan-tunnel
```

If a directory is nonempty, inspect it before removing anything else. No firewall rules are installed by Ravan.
