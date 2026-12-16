# Security Globe

A self-hosted world map – flat or as a 3D globe – that shows **which countries your network talks to**
and **what your UniFi gateway blocked**.

| Flat | Globe |
|---|---|
| ![Flat map](docs/flat.png) | ![Globe](docs/globe.png) |

> 🇩🇪 Ausführliche deutsche Anleitung für Unraid: [docs/anleitung-unraid.md](docs/anleitung-unraid.md)

## What it shows

- **Lookups (cyan):** from the AdGuard Home query log. The IP addresses in the DNS answers are mapped
  to a country with the free DB-IP Country Lite database. Arcs run from your home country to the
  country of the resolved address.
- **Blocked (rose):** connections your UniFi gateway refused (firewall, region blocking, IPS),
  incoming and outgoing, read from the gateway's traffic log. Optional.
- KPIs, a country ranking, a live feed of lookups, top devices, top domains and a list of
  recent blocks. Time range 1–48 h, filter by device.

Why not just use the UniFi traffic log for everything? Without a CyberSecure subscription, UniFi only
logs *blocked* flows. AdGuard fills in the allowed side – by DNS lookups instead of connections.

**Keep in mind:** the country is where the *answering server* is located. Large CDNs (Google,
Cloudflare, Amazon, Akamai) usually answer from a data centre near you, so much traffic shows up in
your own or neighbouring countries. Devices that don't use AdGuard as DNS don't appear.

## Requirements

- AdGuard Home (any recent version) with a login for its web interface
- Optional: a UniFi gateway with UniFi Network 9 or newer and a local API key
  (*Settings → Control Plane → Integrations → Create API Key*)
- Docker, or Python 3.11+

Everything is read-only: Security Globe never changes anything in AdGuard or UniFi.

## Quick start (Docker)

```bash
git clone https://github.com/hflocki/security-globe.git
cd security-globe
cp .env.example .env      # fill in AdGuard and (optionally) UniFi
docker compose up -d --build
```

Open `http://<host>:8088`.

If AdGuard Home runs on the same Docker host with its own IP (macvlan, e.g. Unraid `br0`), use
`docker-compose.br0.yml` instead – see [Networking](#networking).

## Configuration

All settings come from environment variables (`.env`):

| Variable | Default | Meaning |
|---|---|---|
| `ADGUARD_URL` | – | Address of the AdGuard web interface, e.g. `http://192.168.1.2` (add the port if not 80) |
| `ADGUARD_USER` / `ADGUARD_PASS` | – | AdGuard login |
| `UNIFI_URL` | empty | Gateway address, e.g. `https://192.168.1.1`. Empty = no UniFi data |
| `UNIFI_API_KEY` | empty | Local UniFi API key |
| `UNIFI_SITE` | `default` | UniFi site name |
| `UNIFI_VERIFY_TLS` | `false` | Check the gateway certificate (it is usually self-signed) |
| `HOME_COUNTRY` | `DE` | Where the arcs start (ISO 3166-1 alpha-2) |
| `POLL_SECONDS` | `30` | How often the AdGuard query log is read |
| `KEEP_HOURS` | `48` | How long data is kept |
| `PORT` | `8088` | Web port |

`.env` is listed in `.gitignore` – never commit it.

## Networking

On Docker hosts where AdGuard Home has its own IP on a macvlan/ipvlan network (Unraid `br0`),
containers on the default bridge **cannot reach that IP** (`No route to host`). Two fixes:

1. **Host access to custom networks** (Unraid: *Settings → Docker*, advanced view) – then the default
   `docker-compose.yml` works.
2. **Put Security Globe on `br0` too** with `docker-compose.br0.yml` and a free IP:
   ```bash
   docker compose -f docker-compose.br0.yml up -d --build
   ```
   The page is then at `http://<that-ip>:8088`.

AdGuard should resolve client names: *Settings → DNS settings → Private reverse DNS servers* = your
router, and enable *Use private reverse DNS resolvers* and *Enable reverse resolving of clients' IP
addresses*.

## Run without Docker

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
set -a; . ./.env; set +a
python app.py
```

## How it works

- `app.py` – two collectors (AdGuard query log, UniFi traffic flows) writing to SQLite in `data/`,
  plus a small HTTP server with `/api/world` and `/api/summary`
- `static/` – the page; flat map and globe run fully offline, no CDN needed
- The GeoIP database is downloaded on first start and refreshed monthly; country outlines ship with
  the page

## Privacy

The AdGuard query log is effectively the browsing history of everyone at home. Security Globe keeps it
locally only, for `KEEP_HOURS`, and the page has no login – don't expose it to the internet.

## Credits

- Page layout, flat world map and globe adapted from [UniFi Sonar](https://github.com/lexi1986/unifi-sonar)
  by lexi1986 (MIT, `static/sonar/LICENSE-unifi-sonar.txt`)
- [d3-geo / d3-array](https://d3js.org) (ISC, `static/vendor/LICENSE-d3.txt`)
- [IP Geolocation by DB-IP](https://db-ip.com) (CC BY 4.0)
- Country shapes: [Natural Earth](https://www.naturalearthdata.com) (public domain)

## License

MIT – see [LICENSE](LICENSE).
