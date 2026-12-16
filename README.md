# Security Globe

A self-hosted world map – flat or as a 3D globe – that shows **which countries your network talks to**
and **what your UniFi gateway blocked**.

> **Inspired by [UniFi Sonar](https://github.com/lexi1986/unifi-sonar)** by lexi1986. Its world page
> sparked this project, and the page layout, flat map and globe are adapted from it (MIT).
> If you run UniFi, have a look at Sonar – it does a lot more than this.

> 🇩🇪 Ausführliche deutsche Anleitung (Unraid, br0, Home Assistant): [docs/anleitung-unraid.md](docs/anleitung-unraid.md)

| Flat | Globe |
|---|---|
| ![Flat map](docs/flat.png) | ![Globe](docs/globe.png) |

## What it shows

- **Allowed lookups (green):** from the AdGuard Home query log. The IP addresses in the DNS answers are
  mapped to a country with the free DB-IP Country Lite database. Arcs run from your home country to
  the country of the resolved address.
- **Cloud / CDN (violet):** allowed lookups whose address belongs to a big cloud or CDN network
  (Amazon, Cloudflare, Google, Microsoft, Akamai, Fastly, Apple, Meta, Netflix …), detected by the
  network's ASN from the free DB-IP ASN Lite database. For these, the country is often just a
  nearby data centre or a test endpoint – not a sign of anything suspicious. Toggle them on and off
  with their own button.
- **Blocked by AdGuard (orange, dashed):** lookups your DNS filter stopped. AdGuard answers these with
  `0.0.0.0`, so Security Globe resolves the domain once via a public resolver (`BLOCKED_RESOLVER`,
  default `1.1.1.1`, cached for 6 h) to find out where it would have gone.
- **Blocked by UniFi (rose):** connections your UniFi gateway refused (firewall, region blocking, IPS),
  incoming and outgoing, read from the gateway's traffic log. Optional.
- KPIs, a country ranking, a live feed of lookups, top devices, top domains and a list of
  recent blocks. Time range 1–48 h, filter by device.
- Multilingual (German, English – easy to add more, see [Translations](#translations)).

Why not just use the UniFi traffic log for everything? Without a CyberSecure subscription, UniFi only
logs *blocked* flows. AdGuard fills in the allowed side – by DNS lookups instead of connections.

**Keep in mind:** the country is where the *answering server* is located. Large CDNs (Google,
Cloudflare, Amazon, Akamai) usually answer from a data centre near you, so much traffic shows up in
your own or neighbouring countries. Devices that don't use AdGuard as DNS don't appear.

## Requirements

- AdGuard Home with a login for its web interface
- Optional: a UniFi gateway with UniFi Network 9 or newer and a local API key
  (*Settings → Control Plane → Integrations → Create API Key*)
- Docker (amd64 or arm64), or Python 3.11+

Everything is read-only: Security Globe never changes anything in AdGuard or UniFi.

## Install

### Unraid (template)

1. In the Unraid terminal, download the template into your user templates:
   ```bash
   wget -O /boot/config/plugins/dockerMan/templates-user/my-security-globe.xml \
     https://raw.githubusercontent.com/hflocki/security-globe/main/unraid/security-globe.xml
   ```
2. Reload the Docker page → *Add Container* → *Template* → **security-globe** (under *User templates*).
3. Set *Network Type* (`br0` with a fixed IP if AdGuard runs on `br0`, see [Networking](#networking)),
   fill in AdGuard and UniFi, *Apply*.
4. Updates: *Docker → Check for Updates → Apply update* whenever a new version is released.

Alternatively add `https://github.com/hflocki/security-globe` under *Docker → Template repositories*;
Unraid doesn't always pick up single-template repositories, so the `wget` way is more reliable.

Step-by-step guide for every field (German): [docs/anleitung-unraid.md](docs/anleitung-unraid.md).

### Docker

```bash
docker run -d --name security-globe --restart unless-stopped -p 8088:8088 \
  -v /path/to/data:/data \
  -e ADGUARD_URL=http://192.168.1.2 -e ADGUARD_USER=admin -e ADGUARD_PASS=secret \
  -e UNIFI_URL=https://192.168.1.1 -e UNIFI_API_KEY=your-key \
  ghcr.io/hflocki/security-globe:latest
```

### Docker Compose (build from source)

```bash
git clone https://github.com/hflocki/security-globe.git
cd security-globe
cp .env.example .env      # fill in AdGuard and (optionally) UniFi
docker compose up -d --build
```

Open `http://<host>:8088`.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `ADGUARD_URL` | – | Address of the AdGuard web interface, e.g. `http://192.168.1.2` (add the port if not 80) |
| `ADGUARD_USER` / `ADGUARD_PASS` | – | AdGuard login |
| `UNIFI_URL` | empty | Gateway address, e.g. `https://192.168.1.1`. Empty = no UniFi data |
| `UNIFI_API_KEY` | empty | Local UniFi API key |
| `UNIFI_SITE` | `default` | UniFi site name |
| `UNIFI_VERIFY_TLS` | `false` | Check the gateway certificate (it is usually self-signed) |
| `BLOCKED_RESOLVER` | `1.1.1.1` | Public DNS server used to place AdGuard-blocked domains on the map. Empty = don't resolve |
| `ADGUARD_LINK` / `UNIFI_LINK` | empty | Targets of the "Open AdGuard / Open UniFi" buttons. Empty = the URLs above, `-` = hide the button |
| `CLOUD_ASNS` | empty | Extra ASNs to treat as Cloud/CDN, comma separated (e.g. `24940,16276` for Hetzner, OVH). The big providers are built in |
| `IGNORE_DOMAINS` | empty | Domains to leave out completely, comma separated, suffix match (e.g. `aws.dev,connectivitycheck.gstatic.com`) |
| `HOME_COUNTRY` | `DE` | Where the arcs start (ISO 3166-1 alpha-2) |
| `LANGUAGE` | empty | Default UI language (`de`, `en`, …). Empty = follow the browser |
| `POLL_SECONDS` | `30` | How often the AdGuard query log is read |
| `KEEP_HOURS` | `48` | How long data is kept |
| `PORT` | `8088` | Web port |

Never commit your `.env` – it is listed in `.gitignore`.

## Networking

On Docker hosts where AdGuard Home has its own IP on a macvlan/ipvlan network (Unraid `br0`),
containers on the default bridge **cannot reach that IP** (`No route to host`). Two fixes:

1. **Put Security Globe on `br0` too** with its own IP (template: *Network Type* `br0`,
   compose: `docker-compose.br0.yml`). The page is then at `http://<that-ip>:8088`.
2. **Host access to custom networks** (Unraid: *Settings → Docker*, advanced view).

For device names instead of IPs, AdGuard needs reverse DNS: *Settings → DNS settings →
Private reverse DNS servers* = your router, plus *Use private reverse DNS resolvers* and
*Enable reverse resolving of clients' IP addresses*.

## Home Assistant

**As a dashboard:** *Settings → Dashboards → Add dashboard → Webpage*, URL `http://<security-globe-ip>:8088`.
Browsers block `http` pages inside an `https` Home Assistant – use HA over `http` at home or serve
Security Globe through a reverse proxy with `https`.

**As sensors** (`configuration.yaml`):

```yaml
rest:
  - resource: http://192.168.1.10:8088/api/world?hours=24
    scan_interval: 300
    sensor:
      - name: "Security Globe countries"
        value_template: "{{ value_json.totals.countries }}"
        icon: mdi:earth
      - name: "Security Globe lookups"
        value_template: "{{ value_json.totals.queries }}"
      - name: "Security Globe blocked incoming"
        value_template: "{{ value_json.totals.blocks_in }}"
        icon: mdi:shield-alert
      - name: "Security Globe blocked outgoing"
        value_template: "{{ value_json.totals.blocks_out }}"
        icon: mdi:shield-alert-outline
```

## Translations

Each language is one file in `static/i18n/`, e.g. `de.json`, `en.json`. To add a language, copy
`en.json` to `<code>.json`, translate the values and set `_name` (shown in the language menu) and
`_locale` (number and date format). It appears in the menu automatically; missing keys fall back to
English. Pull requests welcome!

## API

- `GET /api/world?hours=6&client=<ip>` – everything the page shows
- `GET /api/summary?hours=6` – compact per-country summary
- `GET /api/languages` – available UI languages

## Run without Docker

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
set -a; . ./.env; set +a
python app.py
```

## Privacy

The AdGuard query log is effectively the browsing history of everyone at home. Security Globe keeps it
locally only, for `KEEP_HOURS`, and the page has no login – don't expose it to the internet.

## Credits

- [UniFi Sonar](https://github.com/lexi1986/unifi-sonar) by lexi1986 – inspiration; page layout,
  flat world map and globe adapted from it (MIT, `static/sonar/LICENSE-unifi-sonar.txt`)
- [d3-geo / d3-array](https://d3js.org) (ISC, `static/vendor/LICENSE-d3.txt`)
- [IP Geolocation by DB-IP](https://db-ip.com) – country and ASN databases (CC BY 4.0)
- Country shapes: [Natural Earth](https://www.naturalearthdata.com) (public domain)

## License

MIT – see [LICENSE](LICENSE).
