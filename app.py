"""Security Globe: which countries your network talks to and what your UniFi gateway blocked.

Two read-only collectors feed one SQLite database:
- AdGuard Home query log: the IPs from the DNS answers are mapped to a country with the free
  DB-IP country database (outgoing lookups).
- UniFi traffic flows (optional): connections the gateway blocked, incoming and outgoing, with the
  country UniFi already attaches to the remote address.

A small web server serves the world page (flat map and globe) and a JSON API.
Configuration via environment variables (see .env.example). Nothing is written back.
"""
from __future__ import annotations

import gzip
import json
import logging
import os
import shutil
import sqlite3
import threading
import time
from datetime import date, datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import dns.exception
import dns.resolver
import maxminddb
import requests

# ---------------------------------------------------------------- configuration
def _url(value: str, scheme: str) -> str:
    """Accept addresses without scheme (e.g. '192.168.1.2') and add the usual one."""
    value = value.strip().rstrip("/")
    return value if not value or "://" in value else f"{scheme}://{value}"


ADGUARD_URL = _url(os.environ.get("ADGUARD_URL", "http://192.168.1.2"), "http")
ADGUARD_USER = os.environ.get("ADGUARD_USER", "")
ADGUARD_PASS = os.environ.get("ADGUARD_PASS", "")
UNIFI_URL = _url(os.environ.get("UNIFI_URL", ""), "https")
UNIFI_API_KEY = os.environ.get("UNIFI_API_KEY", "")
UNIFI_SITE = os.environ.get("UNIFI_SITE", "default")
UNIFI_VERIFY_TLS = os.environ.get("UNIFI_VERIFY_TLS", "false").lower() in ("1", "true", "yes")
# Blocked lookups have no real answer (0.0.0.0); their domains are resolved here to place them on the map.
# Use a public resolver, not AdGuard itself, or the answer would be blocked again. Empty = don't resolve.
BLOCKED_RESOLVER = os.environ.get("BLOCKED_RESOLVER", "1.1.1.1").strip()
# Links for the buttons in the header (default: the addresses above). Set to "-" to hide a button.
ADGUARD_LINK = os.environ.get("ADGUARD_LINK", "").strip() or ADGUARD_URL
UNIFI_LINK = os.environ.get("UNIFI_LINK", "").strip() or UNIFI_URL
# Big cloud / CDN networks (ASNs). Their IPs say little about where a service "is", so allowed lookups
# to them get their own category. CLOUD_ASNS adds more (comma separated), e.g. "24940,16276".
DEFAULT_CLOUD_ASNS = {
    16509, 14618, 8987,          # Amazon / AWS
    13335, 209242,               # Cloudflare
    15169, 396982, 36040, 19527, # Google
    8075, 8068,                  # Microsoft / Azure
    20940, 16625, 21342, 33905,  # Akamai
    54113,                       # Fastly
    714, 6185,                   # Apple
    32934,                       # Meta
    2906,                        # Netflix
    13414,                       # Twitter / X
    22822,                       # Limelight / Edgio
    60068,                       # CDN77 / Datacamp
    396986,                      # Bunny
}
CLOUD_ASNS = DEFAULT_CLOUD_ASNS | {int(x) for x in os.environ.get("CLOUD_ASNS", "").replace(" ", "").split(",") if x.isdigit()}
# Domains to leave out of the map and lists entirely (suffix match), e.g. "aws.dev,connectivitycheck.gstatic.com"
IGNORE_DOMAINS = [d.strip().lower().strip(".") for d in os.environ.get("IGNORE_DOMAINS", "").split(",") if d.strip()]
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "30"))
KEEP_HOURS = int(os.environ.get("KEEP_HOURS", "48"))
PORT = int(os.environ.get("PORT", "8088"))
LANGUAGE = os.environ.get("LANGUAGE", "").lower()[:2]   # empty = follow the browser
HOME_COUNTRY = os.environ.get("HOME_COUNTRY", "DE").upper()
DATA_DIR = Path(os.environ.get("DATA_DIR", "./data"))
STATIC_DIR = Path(__file__).parent / "static"

DB_PATH = DATA_DIR / "globe.db"
GEO_PATH = DATA_DIR / "dbip-country-lite.mmdb"
ASN_PATH = DATA_DIR / "dbip-asn-lite.mmdb"
GEO_MAX_AGE_DAYS = 35
SHAPES_PATH = DATA_DIR / "countries.geojson"
SHAPES_URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
              "geojson/ne_110m_admin_0_countries.geojson")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("security-globe")


# ---------------------------------------------------------------- GeoIP
def _month_candidates() -> list[str]:
    """Current and previous month as YYYY-MM (DB-IP publishes at the start of each month)."""
    t = date.today()
    prev = date(t.year - 1, 12, 1) if t.month == 1 else date(t.year, t.month - 1, 1)
    return [t.strftime("%Y-%m"), prev.strftime("%Y-%m")]


def _download_dbip(kind: str, path: Path) -> None:
    """Download a free DB-IP database (country-lite / asn-lite) if missing or older than GEO_MAX_AGE_DAYS."""
    if path.exists() and time.time() - path.stat().st_mtime < GEO_MAX_AGE_DAYS * 86400:
        return
    for month in _month_candidates():
        url = f"https://download.db-ip.com/free/dbip-{kind}-lite-{month}.mmdb.gz"
        try:
            r = requests.get(url, timeout=60, stream=True)
            if r.status_code != 200:
                continue
            tmp = path.with_suffix(".tmp")
            with gzip.GzipFile(fileobj=r.raw) as gz, open(tmp, "wb") as f:
                shutil.copyfileobj(gz, f)
            tmp.replace(path)
            log.info("DB-IP %s database updated (%s)", kind, month)
            return
        except requests.RequestException as e:
            log.warning("DB-IP %s download failed: %s", kind, e)


def ensure_geo_db() -> None:
    _download_dbip("country", GEO_PATH)
    _download_dbip("asn", ASN_PATH)
    if not GEO_PATH.exists():
        raise SystemExit("No GeoIP database available and download failed")


def ensure_shapes() -> None:
    """Country outlines for the globe, served locally so the page doesn't depend on a CDN path."""
    if SHAPES_PATH.exists():
        return
    try:
        r = requests.get(SHAPES_URL, timeout=60)
        r.raise_for_status()
        SHAPES_PATH.write_bytes(r.content)
        log.info("Country shapes downloaded")
    except requests.RequestException as e:
        log.warning("Country shapes download failed: %s", e)


class Geo:
    def __init__(self) -> None:
        self._reader = maxminddb.open_database(str(GEO_PATH))
        self._asn = maxminddb.open_database(str(ASN_PATH)) if ASN_PATH.exists() else None
        self._loaded = (GEO_PATH.stat().st_mtime, ASN_PATH.stat().st_mtime if ASN_PATH.exists() else 0)

    def country(self, ip: str) -> str | None:
        try:
            rec = self._reader.get(ip)
        except ValueError:
            return None
        return ((rec or {}).get("country") or {}).get("iso_code")

    def asn(self, ip: str) -> tuple[int | None, str | None]:
        if not self._asn:
            return None, None
        try:
            rec = self._asn.get(ip) or {}
        except ValueError:
            return None, None
        return rec.get("autonomous_system_number"), rec.get("autonomous_system_organization")

    def reload_if_changed(self) -> None:
        now = (GEO_PATH.stat().st_mtime, ASN_PATH.stat().st_mtime if ASN_PATH.exists() else 0)
        if now != self._loaded:
            self._reader.close()
            if self._asn:
                self._asn.close()
            self.__init__()


# ---------------------------------------------------------------- storage
def db_connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS queries (
            ts INTEGER NOT NULL, client TEXT, client_name TEXT, domain TEXT,
            ip TEXT, cc TEXT, blocked INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_queries_ts ON queries(ts);
        CREATE TABLE IF NOT EXISTS state (k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS blocks (
            id TEXT PRIMARY KEY, ts INTEGER NOT NULL, dir TEXT, cc TEXT, remote_ip TEXT,
            port INTEGER, local TEXT, policy TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_blocks_ts ON blocks(ts);
    """)
    cols = {r[1] for r in con.execute("PRAGMA table_info(queries)")}
    if "asn" not in cols:   # added in 1.1: network owner of the resolved address
        con.execute("ALTER TABLE queries ADD COLUMN asn INTEGER")
        con.execute("ALTER TABLE queries ADD COLUMN org TEXT")
    return con


def get_state(con: sqlite3.Connection, k: str) -> str | None:
    row = con.execute("SELECT v FROM state WHERE k=?", (k,)).fetchone()
    return row[0] if row else None


def set_state(con: sqlite3.Connection, k: str, v: str) -> None:
    con.execute("INSERT INTO state(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))


# ---------------------------------------------------------------- AdGuard
def parse_time(s: str) -> float:
    """AdGuard uses RFC 3339 with nanoseconds; Python only parses microseconds."""
    if "." in s:
        head, rest = s.split(".", 1)
        frac = "".join(ch for ch in rest if ch.isdigit())
        tz = rest[len(frac):]
        s = f"{head}.{frac[:6].ljust(6, '0')}{tz}"
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def fetch_new(session: requests.Session, last_time: str | None, max_pages: int = 20) -> list[dict]:
    """Query-log entries newer than last_time (newest first from AdGuard, returned oldest first)."""
    out: list[dict] = []
    older_than = ""
    for _ in range(max_pages):
        params = {"limit": 500}
        if older_than:
            params["older_than"] = older_than
        r = session.get(f"{ADGUARD_URL}/control/querylog", params=params, timeout=30)
        r.raise_for_status()
        page = r.json().get("data") or []
        if not page:
            break
        for e in page:
            if last_time and e.get("time", "") <= last_time:
                return list(reversed(out))
            out.append(e)
        older_than = page[-1].get("time", "")
        if not last_time:     # first run: one page is enough
            break
    return list(reversed(out))


class BlockedResolver:
    """Resolves domains of blocked lookups via a public resolver, with a cache and a per-poll budget."""
    TTL = 6 * 3600
    BUDGET = 150   # new lookups per poll, so a burst of blocked queries can't stall the collector

    def __init__(self, server: str) -> None:
        self.cache: dict[str, tuple[str | None, float]] = {}
        self.budget = self.BUDGET
        self.res = None
        if server:
            self.res = dns.resolver.Resolver(configure=False)
            self.res.nameservers = [server]
            self.res.lifetime = 2.0

    def new_poll(self) -> None:
        self.budget = self.BUDGET
        if len(self.cache) > 20000:
            self.cache.clear()

    def ip(self, domain: str) -> str | None:
        if not self.res or not domain:
            return None
        hit = self.cache.get(domain)
        if hit and time.time() - hit[1] < self.TTL:
            return hit[0]
        if self.budget <= 0:
            return None
        self.budget -= 1
        ip = None
        try:
            ans = self.res.resolve(domain, "A")
            ip = next((r.address for r in ans if r.address != "0.0.0.0"), None)
        except (dns.exception.DNSException, OSError):
            pass
        self.cache[domain] = (ip, time.time())
        return ip


def _real_ip(value: str | None) -> str | None:
    return None if not value or value in ("0.0.0.0", "::") else value


def to_row(e: dict, geo: Geo, resolver: BlockedResolver | None = None) -> tuple:
    q = e.get("question") or {}
    info = e.get("client_info") or {}
    ip = _real_ip(next((a.get("value") for a in (e.get("answer") or []) if a.get("type") in ("A", "AAAA")), None))
    blocked = 1 if str(e.get("reason", "")).startswith("Filtered") else 0
    if blocked:
        ip = _real_ip(next((a.get("value") for a in (e.get("original_answer") or [])
                            if a.get("type") in ("A", "AAAA")), None))
        if not ip and resolver:
            ip = resolver.ip((q.get("name") or "").rstrip("."))
    return (
        int(parse_time(e["time"])),
        e.get("client"),
        info.get("name") or None,
        (q.get("name") or "").rstrip("."),
        ip,
        geo.country(ip) if ip else None,
        blocked,
        *(geo.asn(ip) if ip else (None, None)),
    )


def collector(con: sqlite3.Connection, lock: threading.Lock) -> None:
    session = requests.Session()
    session.auth = (ADGUARD_USER, ADGUARD_PASS)
    geo = Geo()
    resolver = BlockedResolver(BLOCKED_RESOLVER)
    last_geo_check = time.time()
    while True:
        try:
            with lock:
                last_time = get_state(con, "last_time")
            entries = fetch_new(session, last_time)
            if entries:
                resolver.new_poll()
                rows = [to_row(e, geo, resolver) for e in entries if e.get("time")]
                with lock, con:
                    con.executemany("INSERT INTO queries (ts, client, client_name, domain, ip, cc, blocked, asn, org) "
                                    "VALUES (?,?,?,?,?,?,?,?,?)", rows)
                    set_state(con, "last_time", entries[-1]["time"])
                    con.execute("DELETE FROM queries WHERE ts < ?", (int(time.time()) - KEEP_HOURS * 3600,))
                log.info("%d new queries", len(rows))
            if time.time() - last_geo_check > 86400:
                last_geo_check = time.time()
                ensure_geo_db()
                geo.reload_if_changed()
        except Exception as e:  # noqa: BLE001 - keep polling whatever happens
            log.warning("Poll failed: %s", e)
        time.sleep(POLL_SECONDS)


# ---------------------------------------------------------------- UniFi blocked flows
def to_block(f: dict) -> tuple:
    src, dst = f.get("source") or {}, f.get("destination") or {}
    incoming = f.get("direction") == "incoming"
    remote, local = (src, dst) if incoming else (dst, src)
    local_name = local.get("client_name") or local.get("device_name") or local.get("ip")
    policy = ((f.get("policies") or [{}])[0] or {}).get("name") or f.get("policy_type")
    ts = f.get("time") or f.get("flow_end_time") or f.get("flow_start_time") or 0
    cc = (remote.get("region") or remote.get("country") or "").upper()[:2] or None
    return (f.get("id") or f"{ts}-{src.get('ip')}-{dst.get('ip')}-{dst.get('port')}", int(ts / 1000),
            "in" if incoming else "out", cc, remote.get("ip"), dst.get("port"), local_name, policy)


def unifi_collector(con: sqlite3.Connection, lock: threading.Lock) -> None:
    session = requests.Session()
    session.headers.update({"X-API-KEY": UNIFI_API_KEY, "Accept": "application/json"})
    session.verify = UNIFI_VERIFY_TLS
    if not UNIFI_VERIFY_TLS:
        requests.packages.urllib3.disable_warnings()  # self-signed gateway certificate
    url = f"{UNIFI_URL}/proxy/network/v2/api/site/{UNIFI_SITE}/traffic-flows"
    first = True
    while True:
        try:
            now = int(time.time() * 1000)
            since = now - (KEEP_HOURS if first else 0.2) * 3600 * 1000   # backfill once, then 12-minute overlap
            rows: list[tuple] = []
            for page in range(200 if first else 20):
                r = session.post(url, timeout=30, json={"timestampFrom": int(since), "timestampTo": now,
                                                        "pageNumber": page, "pageSize": 500})
                r.raise_for_status()
                body = r.json()
                rows += [to_block(f) for f in body.get("data", []) if (f.get("action") or "allowed") != "allowed"]
                if page + 1 >= body.get("total_page_count", 1):
                    break
            with lock, con:
                before = con.total_changes
                con.executemany("INSERT OR IGNORE INTO blocks VALUES (?,?,?,?,?,?,?,?)", rows)
                con.execute("DELETE FROM blocks WHERE ts < ?", (int(time.time()) - KEEP_HOURS * 3600,))
                new = con.total_changes - before
            if new:
                log.info("UniFi: %d new blocked flows", new)
            first = False
        except Exception as e:  # noqa: BLE001 - keep polling whatever happens
            log.warning("UniFi poll failed: %s", e)
        time.sleep(60)


# ---------------------------------------------------------------- summary API
def summary(con: sqlite3.Connection, hours: int, client: str | None) -> dict:
    since = int(time.time()) - hours * 3600
    where, args = "ts >= ?", [since]
    if client:
        where += " AND client = ?"
        args.append(client)

    countries = {}
    for cc, n, devices in con.execute(
            f"SELECT cc, COUNT(*), COUNT(DISTINCT client) FROM queries "
            f"WHERE {where} AND cc IS NOT NULL AND blocked = 0 GROUP BY cc", args):
        countries[cc] = {"queries": n, "devices": devices, "domains": [], "clients": []}
    for cc, dom, n in con.execute(
            f"SELECT cc, domain, COUNT(*) AS n FROM queries WHERE {where} AND cc IS NOT NULL AND blocked = 0 "
            f"GROUP BY cc, domain ORDER BY n DESC", args):
        if len(countries[cc]["domains"]) < 15:
            countries[cc]["domains"].append({"domain": dom, "queries": n})
    for cc, cl, name, n in con.execute(
            f"SELECT cc, client, MAX(client_name), COUNT(*) AS n FROM queries "
            f"WHERE {where} AND cc IS NOT NULL AND blocked = 0 GROUP BY cc, client ORDER BY n DESC", args):
        if len(countries[cc]["clients"]) < 15:
            countries[cc]["clients"].append({"client": cl, "name": name, "queries": n})

    clients = [{"client": c, "name": n, "queries": q, "blocked": b} for c, n, q, b in con.execute(
        "SELECT client, MAX(client_name), COUNT(*), SUM(blocked) FROM queries WHERE ts >= ? "
        "GROUP BY client ORDER BY COUNT(*) DESC", (since,))]
    total, blocked = con.execute(f"SELECT COUNT(*), COALESCE(SUM(blocked),0) FROM queries WHERE {where}", args).fetchone()
    return {"hours": hours, "home": HOME_COUNTRY, "total": total, "blocked": blocked,
            "countries": countries, "clients": clients}


def world(con: sqlite3.Connection, hours: int, client: str | None) -> dict:
    """Data for the world page: per country, per device, per domain and the latest lookups.

    out_n = all AdGuard lookups with a country (ok_n allowed + ag_n blocked by AdGuard),
    blocked_n = connections blocked by the UniFi gateway.
    """
    since = int(time.time()) - hours * 3600
    where, args = "ts >= ?", [since]
    for d in IGNORE_DOMAINS:   # suffix match: "aws.dev" hides aws.dev and *.aws.dev
        where += " AND domain <> ? AND domain NOT LIKE ?"
        args += [d, f"%.{d}"]
    if client:
        where += " AND client = ?"
        args.append(client)
    name = "COALESCE(MAX(client_name), client)"
    # COALESCE: rows from before the ASN lookup have asn NULL, which would turn SUM() into NULL
    cloud = f"(blocked = 0 AND COALESCE(asn, 0) IN ({','.join(str(a) for a in sorted(CLOUD_ASNS))}))"

    countries = {}
    for cc, n, ag, cl, dev in con.execute(
            f"SELECT cc, COUNT(*), COALESCE(SUM(blocked), 0), COALESCE(SUM({cloud}), 0), COUNT(DISTINCT client) FROM queries "
            f"WHERE {where} AND cc IS NOT NULL GROUP BY cc", args):
        countries[cc] = {"cc": cc, "out_n": n, "ok_n": n - ag - cl, "cloud_n": cl, "ag_n": ag, "in_n": 0,
                         "blocked_n": 0, "bytes": n, "devices": dev, "domains": [], "clients": []}
    for cc, dom, n, ag, cl, org in con.execute(
            f"SELECT cc, domain, COUNT(*) AS n, MAX(blocked), MAX({cloud}), MAX(org) FROM queries "
            f"WHERE {where} AND cc IS NOT NULL GROUP BY cc, domain ORDER BY n DESC", args):
        if len(countries[cc]["domains"]) < 10:
            countries[cc]["domains"].append({"name": dom, "n": n, "blocked": bool(ag), "cloud": bool(cl), "org": org})
    for cc, cl, nm, n in con.execute(
            f"SELECT cc, client, {name}, COUNT(*) AS n FROM queries WHERE {where} AND cc IS NOT NULL "
            f"GROUP BY cc, client ORDER BY n DESC", args):
        if len(countries[cc]["clients"]) < 10:
            countries[cc]["clients"].append({"client": cl, "name": nm, "n": n})

    # UniFi blocks (not filtered by device: the gateway reports addresses, not AdGuard clients)
    blocks_by_cc: dict[str, list] = {}
    for cc, dirn, port, policy, local, n, sources, last in con.execute(
            "SELECT cc, dir, port, policy, local, COUNT(*), COUNT(DISTINCT remote_ip), MAX(ts) FROM blocks "
            "WHERE ts >= ? AND cc IS NOT NULL GROUP BY cc, dir, port, policy, local ORDER BY COUNT(*) DESC", (since,)):
        blocks_by_cc.setdefault(cc, []).append({"dir": dirn, "port": port, "by": policy, "target": local,
                                                "n": n, "sources": sources, "last": last})
    for cc, items in blocks_by_cc.items():
        c = countries.setdefault(cc, {"cc": cc, "out_n": 0, "ok_n": 0, "cloud_n": 0, "ag_n": 0, "in_n": 0, "blocked_n": 0,
                                      "bytes": 0, "devices": 0, "domains": [], "clients": []})
        c["blocked_n"] = sum(i["n"] for i in items)
        c["blocked_in"] = sum(i["n"] for i in items if i["dir"] == "in")
        c["blocked_out"] = c["blocked_n"] - c["blocked_in"]
        c["blocked"] = items[:8]
    blocks_in, blocks_out = con.execute(
        "SELECT COALESCE(SUM(dir = 'in'), 0), COALESCE(SUM(dir = 'out'), 0) FROM blocks WHERE ts >= ?", (since,)).fetchone()
    recent_blocks = [{"ts": ts, "dir": d, "cc": cc, "target": loc, "by": pol, "port": port, "ip": ip}
                     for ts, d, cc, loc, pol, port, ip in con.execute(
                         "SELECT ts, dir, cc, local, policy, port, remote_ip FROM blocks WHERE ts >= ? "
                         "ORDER BY ts DESC LIMIT 40", (since,))]

    clients = [{"client": c, "name": nm, "n": n, "ag": ag, "countries": k} for c, nm, n, ag, k in con.execute(
        f"SELECT client, {name}, COUNT(*), COALESCE(SUM(blocked), 0), COUNT(DISTINCT cc) FROM queries WHERE {where} "
        f"GROUP BY client ORDER BY COUNT(*) DESC LIMIT 25", args)]
    domains = [{"name": d, "cc": cc, "n": n, "blocked": bool(ag), "cloud": bool(cl), "org": org}
               for d, cc, n, ag, cl, org in con.execute(
                   f"SELECT domain, MAX(cc), COUNT(*), MAX(blocked), MAX({cloud}), MAX(org) FROM queries WHERE {where} "
                   f"GROUP BY domain ORDER BY COUNT(*) DESC LIMIT 25", args)]
    recent = [{"ts": ts, "name": nm or cl, "domain": d, "cc": cc, "blocked": bool(b), "cloud": bool(c), "org": org}
              for ts, cl, nm, d, cc, b, c, org in con.execute(
                  f"SELECT ts, client, client_name, domain, cc, blocked, {cloud}, org FROM queries WHERE {where} "
                  f"ORDER BY ts DESC LIMIT 40", args)]
    total, blocked, cloud_total, devices = con.execute(
        f"SELECT COUNT(*), COALESCE(SUM(blocked), 0), COALESCE(SUM({cloud}), 0), COUNT(DISTINCT client) "
        f"FROM queries WHERE {where}", args).fetchone()
    unknown = con.execute(f"SELECT COUNT(*) FROM queries WHERE {where} AND cc IS NULL", args).fetchone()[0]
    all_clients = [{"client": c, "name": nm} for c, nm in con.execute(
        f"SELECT client, {name} FROM queries WHERE ts >= ? GROUP BY client ORDER BY COUNT(*) DESC", (since,))]
    return {"home": HOME_COUNTRY, "hours": hours,
            "unifi": bool(UNIFI_URL and UNIFI_API_KEY),
            "links": {"adguard": "" if ADGUARD_LINK == "-" else ADGUARD_LINK,
                      "unifi": "" if UNIFI_LINK == "-" else UNIFI_LINK},
            "totals": {"countries": len(countries), "queries": total, "blocked": blocked, "cloud": cloud_total, "devices": devices,
                       "unknown": unknown, "blocks_in": blocks_in, "blocks_out": blocks_out},
            "recent_blocks": recent_blocks,
            "countries": list(countries.values()), "clients": clients, "domains": domains, "recent": recent,
            "all_clients": all_clients}


def make_handler(con: sqlite3.Connection, lock: threading.Lock):
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(STATIC_DIR), **kw)

        def log_message(self, *_):   # keep the container log quiet
            pass

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/api/languages":
                langs = []
                for f in sorted((STATIC_DIR / "i18n").glob("*.json")):
                    try:
                        langs.append({"code": f.stem, "name": json.loads(f.read_text("utf-8")).get("_name", f.stem)})
                    except ValueError:
                        log.warning("Invalid language file %s", f.name)
                return self._send_json({"default": LANGUAGE or None, "languages": langs})
            if url.path == "/countries.geojson":
                return self._send_file(SHAPES_PATH, "application/geo+json")
            if url.path not in ("/api/summary", "/api/world"):
                return super().do_GET()
            q = parse_qs(url.query)
            hours = max(1, min(KEEP_HOURS, int((q.get("hours") or ["6"])[0])))
            client = (q.get("client") or [None])[0] or None
            fn = world if url.path == "/api/world" else summary
            with lock:
                data = fn(con, hours, client)
            self._send_json(data)

        def _send_json(self, data):
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path: Path, ctype: str):
            if not path.exists():
                self.send_error(404, "not downloaded yet")
                return
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ensure_geo_db()
    ensure_shapes()
    con, lock = db_connect(), threading.Lock()
    threading.Thread(target=collector, args=(con, lock), daemon=True).start()
    if UNIFI_URL and UNIFI_API_KEY:
        threading.Thread(target=unifi_collector, args=(con, lock), daemon=True).start()
        log.info("Reading blocked flows from %s", UNIFI_URL)
    log.info("Listening on port %d, reading %s", PORT, ADGUARD_URL)
    ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(con, lock)).serve_forever()


if __name__ == "__main__":
    main()
