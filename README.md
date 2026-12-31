# Ravan · روان

**Reverse TCP and UDP forwarding for two Linux servers** · [راهنمای فارسی](README_FA.md) · [3x-ui](docs/3x-ui.md) · [Testing](docs/testing.md) · [How it works](docs/design.md)

Ravan forwards user-selected ports to an existing service on a second host. The host running 3x-ui opens all inter-server connections. Keep authentication, subscriptions, client links and inbound settings in your panel.

> **0.2 preview** · Tested on isolated Linux loopback with V2Ray. No public-route comparison or independent security audit yet. Try an unused port before moving users.

```mermaid
flowchart LR
  C[V2Ray client] -->|Public port P| I[Iran · entry]
  K[Kharej · dialer] -->|Outbound TLS + optional UDP on T| I
  K -->|127.0.0.1 port Q| X[Existing 3x-ui inbound]
```

Arrows show **who opens each connection**. Payload moves both ways. The user connects to `Iran:P`. With `443=2096`, the inbound listens on `127.0.0.1:2096`. The separate tunnel port `T` is for the dialer only.

## [Pulse · profile 5](docs/pulse.md)

The new default for fresh pairs carries many TCP streams over fixed reverse TLS trunks. For small reads, a bandwidth-limited authenticated UDP copy can deliver the next bytes early, even when the public inbound uses TCP. The reliable copy remains on TLS. Missing bytes are never skipped.

Local verification covered 32 streams over two trunks, deliberate TLS delay, lost UDP copies, and real V2Ray VLESS and Shadowsocks endpoints. See [test methodology](docs/pulse.md#evidence-and-limits).

Existing installations keep their selected profile. Update both nodes and choose menu **10** on each to change the profile without rotating keys. Restarts disconnect users. For Pulse, use the same trunk count on both hosts and check `trunks` in Status.

## Other profiles and native UDP

- **Profiles 1–4** use a pool of ready TLS 1.3 connections. A stream takes its own connection. The dialer replenishes the pool immediately.
- **Native UDP** uses a separate authenticated datagram path with a dedicated TLS backup. UDP clients consume zero warm TCP slots.
- **Game** sends packets up to 384 bytes on both paths when available. Each receiver accepts the first copy. This spends bandwidth to reduce the impact of occasional loss. Both paths may share one physical bottleneck.
- **Auto** enables small-packet duplication when probes show loss or high variation. **Speed** avoids intentional duplication. **TCP only** is suitable for a TCP-only listener.

If the client wraps game traffic inside VLESS over TCP, Ravan sees TCP. Choosing Game cannot extract UDP from an encrypted stream. Use an inbound and client with real native UDP on the public port to exercise the datagram path.

## Install

Use two IPv4 Linux hosts with systemd, Python 3.10+, OpenSSL, python3-cryptography and Git. Target systems are Ubuntu 22.04+ and Debian 12+. The installer can fetch missing runtime packages with apt. Run the following on **both** machines from a trusted directory.

```bash
git clone https://github.com/Mohammad858m/Ravan.git
cd Ravan
sudo bash install.sh
```

Open the menu again with `sudo ravan`. For offline installation, copy the [source archive](https://github.com/Mohammad858m/Ravan/archive/refs/heads/main.zip) to each server, extract it, ensure dependencies are present and run `sudo bash install.sh` in the extracted directory.

1. **Iran → 1**. Enter the Iran address reachable by Kharej, the tunnel port, the forwarding list, a profile and the number of persistent trunks or warm TCP connections. Review the destinations and confirm.
2. **Kharej → 2**. Paste the private `ravan://` link into the hidden prompt. Verify all destinations before confirming. This link contains a reusable credential. A private key never needs to leave Iran.
3. **3x-ui on Kharej**. Create an authenticated inbound on the target port. Bind to loopback when possible. Keep the panel admin port separate.
4. **Client**. Import the panel link and set its server address to Iran and port to the public forwarded port. Preserve credentials, server name and transport settings.
5. **Iran → 3**. Look for `trunks` (Pulse) or `warm` above zero and, for a UDP profile, `game_path`. See [testing and diagnostics](docs/testing.md).

| Entry in Forwarded ports | Iran | Kharej loopback |
|---|---|---|
| `443` | 443 | 443 |
| `443=2096` | 443 | 2096 |
| `8443=127.0.0.1:9443` | 8443 | 9443 |
| `9000-9002` | 9000 through 9002 | Same ports |
| `443,8443=2096` | 443 and 8443 | 443 and 2096 |

Both prompts are editable. The defaults are 24443 for the tunnel and 443 for forwarding. Up to 64 distinct forwarded ports per pair. Use a different number for the tunnel.

### Firewall and deployment

Allow the selected public ports on Iran from intended clients. Restrict the Iran tunnel port to the Kharej egress IP where possible. Use TCP for all profiles and add UDP for Auto, Game, Speed and Pulse. Kharej initiates outbound traffic. The installer leaves firewall rules, sysctls, SSH, Xray and 3x-ui unchanged.

The service runs as `ravan-tunnel`. The menu runs as root. Review [security, limits and removal](docs/design.md) before deployment.

### Project

The reverse setup flow was inspired by [BackPack](https://github.com/AminMGMT/BackPack). Ravan is an independent Python implementation with its own wire format. The two tools cannot pair with one another. See [the menu comparison](docs/backpack-fa.md).
