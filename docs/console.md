# Ravan 0.6 · Private console

For direct access without an SSH forward, see [public HTTPS setup](public.md).

[راهنمای فارسی](../README_FA.md) · [Desktop preview](dashboard.png) · [Mobile preview](mobile.png) · [Persian preview](persian.png)

## Open through SSH

Run `sudo ravan panel` or choose **11** in `sudo ravan` on the server. The process prints a fresh random session key and listens only on `127.0.0.1:9380`. Keep this terminal open. Configure a **local SSH forward** in your SSH client to remote `127.0.0.1:9380`. With OpenSSH, run the following from your workstation, replacing the login and host.

```bash
ssh -N -L 127.0.0.1:9380:127.0.0.1:9380 user@IRAN_HOST
ssh -N -L 127.0.0.1:9381:127.0.0.1:9380 user@KHAREJ_HOST
```

Use separate terminals for these commands. Visit [the Iran console](http://127.0.0.1:9380) and [the Kharej console](http://127.0.0.1:9381) on your workstation. Each server has its own key. Never expose 9380 publicly or use it as a forwarding target.

This is a privileged local admin process, launched on demand. It stops after two hours or Ctrl+C. Sign out forgets the key in that browser tab. Stop the process to invalidate the shared key, then start a new session to rotate it. Tunnel services continue after closing the panel. Only run this on a trusted system. Leave the network binding at loopback.

## Operate multiple tunnels

- **New tunnel** creates the primary `main` or a named tunnel. Use a distinct name (lowercase English letters, numbers and hyphens, starting with a letter) and non-overlapping ports. The name is local to this server. The panel supports up to 24 configured tunnels including main.
- Create Iran first. Use **Link** to copy its private pairing link, choose Kharej on the second host, then **Review link**. Check the peer address and every mapping before confirming. Never forward SSH, management panels or local administrative services.
- **Edit** changes ports, profile and pool size on this node and restarts that tunnel. Repeat on the other node. A local restart failure during an edit restores the previous configuration. A successful startup does not verify remote reachability. Creating a new tunnel that cannot start may leave a saved configuration for correction.
- **Stop**, **Start**, **Restart** and **Remove** only affect the selected local instance. Stop is temporary until boot. Removal disables the unit and erases that instance’s credentials. Remove both sides to retire a pair.
- The terminal menu controls the main pair. Use `sudo systemctl status ravan@NAME` and `sudo journalctl -u ravan@NAME -f` for named instances. Their configuration is under `/etc/ravan-pairs/NAME`. Protect these files like the primary credentials.
- The web and terminal menus start in English. Click **فارسی** in the browser or enter **L** in the terminal. Web language is stored per browser origin. CLI language is saved on that server. System logs, protocol names and native system errors can remain in English. Terminal fonts and RTL rendering are controlled by your terminal emulator.
- Geist and Geist Mono Latin variable fonts from Fontsource 6.0.2 are served locally with their OFL licenses. To use licensed Persian fonts, choose **فارسی → فونت** and select YekanBakh-Regular.woff2, YekanBakh-Bold.woff2 and YekanBakh-ExtraBlack.woff2 together. The files stay in browser storage on this origin. No Persian font binaries are included in Git.

## Read the numbers

Traffic is useful application payload in the upload and download directions. It excludes headers, probes and redundant copies. It resets on service restart. Active IPs counts distinct TCP source addresses and recent UDP sources on Iran. NAT can combine many people into one address. User accounts remain in 3x-ui.

Client RTT estimates the client-to-entry TCP leg from Linux TCP_INFO. It samples incoming TCP sockets and up to 64 live sockets per second with a rolling 30-second median. It is not a measurement of a single phone when several clients are active. Tunnel RTT displays the fastest available trunk estimate or a TLS probe. Public TCP and internal probe latencies are different measurements. UDP loss is probe loss on the inter-server leg. Missing samples display a dash. Older services must be restarted after upgrade to produce new telemetry.

The UI refreshes every two seconds. It retains up to 60 samples per tunnel while the tab is open. RUNNING means fresh telemetry, not proof that the far endpoint is reachable. Verify the trunk count and the actual client.

## Smart · profile 6

Smart uses Pulse framing. Both profiles score new streams using a smoothed per-trunk RTT, a send backlog penalty and active stream count. A heartbeat measures each TLS trunk about every two seconds. Existing TCP connections stay on their original trunk.

Smart monitors the two transport probes. With at least eight UDP samples, each node can update its local policy at most once every six seconds, using up to 20 recent results. Game duplicates small UDP packets during high loss or variation. Speed avoids optional copies when the UDP route is slower than TLS by more than 12 ms. Pulse is the normal policy and Auto covers an unavailable native route. This changes copy behavior, without a service restart or a change of physical route. It cannot make an intrinsically slow route short.

## Android test

Use v2rayNG **Real Delay** five times on the same network and target before and after a change. The [Android core](https://github.com/2dust/AndroidLibXrayLite/blob/main/libv2ray_utils.go) measures a request to a URL through the core. A TCP handshake to the public server, the in-game RTT and Real Delay can be quite different.

Enter the results manually under **Phone test**. The median and difference from the previous run stay in the current page. The panel never contacts your phone. Record failures separately. Avoid changing the URL, bypassing the proxy or using a closer target merely to lower the displayed number. If the client leg is slow, compare mobile data and Wi-Fi under otherwise identical conditions. If the tunnel leg dominates, test another authorized provider or location. If both are low, check the exit-to-target path, DNS and connection setup.

## Verification

Run `python3 -m unittest test_menu test_panel`, `TEST_PROFILE=smart python3 test_pulse.py /path/to/v2ray` and `python3 test_local.py /path/to/v2ray` in a test environment. Local tests covered role pairing, access controls, editor rollback with mocked systemd operations, TCP, UDP, RTT counters and byte totals. Browser checks used Chrome with a synthetic local server status. Production Linux service management, real mobile latency, sustained load and public-route behavior require separate validation.

For an additional Xray client check, run `TEST_PROFILE=smart TEST_XRAY_CORE=/path/to/xray python3 test_pulse.py /path/to/v2ray`. The local VLESS TCP test uses a V2Fly inbound and verifies an echo through both client cores. This test uses the flat outbound settings supported by Xray 26.12.31. It does not exercise Android VPN routing, a phone, or a production 3x-ui server.

See [Latency analyzer](latency.md) for response times, priority counters and queue metrics.
