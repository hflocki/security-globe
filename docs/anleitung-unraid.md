# Security Globe auf Unraid – Schritt für Schritt

Security Globe ist inspiriert von [UniFi Sonar](https://github.com/lexi1986/unifi-sonar); Seitenaufbau,
Karte und Globus stammen von dort (MIT).

Diese Anleitung richtet Security Globe auf einem Unraid-Server ein, auf dem AdGuard Home bereits als
Docker-Container läuft, und bindet es anschließend in Home Assistant ein. Die IP-Adressen sind
Beispiele – ersetze sie durch deine eigenen.

| Beispiel | Bedeutung |
|---|---|
| `192.168.1.1` | UniFi-Gateway |
| `192.168.1.2` | AdGuard Home (eigene IP im Netz `br0`) |
| `192.168.1.10` | Security Globe (freie IP, außerhalb des DHCP-Bereichs) |

---

## 1. Voraussetzungen

- Unraid mit aktiviertem Docker
- AdGuard Home läuft, und du kennst Adresse, Benutzer und Passwort der Weboberfläche
- Optional für die roten „Blockiert“-Bögen: UniFi-Gateway mit UniFi Network 9 oder neuer

## 2. AdGuard vorbereiten

### Gerätenamen statt IP-Adressen

In AdGuard unter **Einstellungen → DNS-Einstellungen → Private Reverse-DNS-Server**:

1. Hauptschalter **Private Reverse-DNS-Resolver** einschalten
2. Serveradresse: dein Gateway, z. B. `192.168.1.1`
3. **Reverse-Lookup von Client-IP-Adressen** einschalten
4. Speichern

Geräte, die keinen Namen melden, legst du unter **Einstellungen → Client-Einstellungen** von Hand an.

### Alle Geräte über AdGuard leiten

Security Globe sieht nur Geräte, die AdGuard als DNS benutzen. In UniFi unter
**Settings → Networks → (Netz) → DHCP → DNS Server** auf *Manual* stellen und **nur** die AdGuard-IP
eintragen. Geräte, die nicht gefiltert werden sollen, schaltest du in AdGuard pro Client frei
(*Globale Einstellungen verwenden* aus, *Anfragen filtern* aus).

## 3. UniFi-API-Key anlegen (optional)

In UniFi Network: **Settings → Control Plane → Integrations → Create API Key**.
Direkt erreichbar unter `https://192.168.1.1/network/default/integrations/`.

- Mit dem **Owner-Konto** anmelden, sonst fehlt der Menüpunkt
- Den Key sofort kopieren – er wird nur einmal angezeigt
- Es muss ein **lokaler** Key sein, nicht einer aus dem Site Manager (unifi.ui.com)

Ohne CyberSecure-Abo protokolliert UniFi nur **blockierte** Verbindungen. Genau die zeigt Security
Globe als rote Bögen; die erlaubten Verbindungen kommen über AdGuard.

## 4. Das br0-Thema verstehen

Läuft AdGuard im Netz **br0** mit eigener IP, kann ein Container im normalen Bridge-Netz auf demselben
Unraid-Server diese IP **nicht erreichen** (`No route to host`). Das ist eine Eigenheit von macvlan
unter Docker, kein Fehler von Security Globe.

Die einfachste Lösung: Security Globe bekommt ebenfalls eine eigene IP im Netz **br0**. Das stellst
du im nächsten Schritt direkt im Formular ein.

Alternative für alle Container: **Settings → Docker** → *Enable Docker* auf *No* → *Apply* →
Advanced View → **Host access to custom networks** auf *Enabled* → *Enable Docker* auf *Yes* → *Apply*.
Dann geht auch das normale Bridge-Netz mit Port 8088.

Vorher prüfen, ob die gewünschte IP frei ist: `ping 192.168.1.10` – keine Antwort heißt frei. Am
besten eine Adresse außerhalb des DHCP-Bereichs wählen.

## 5. Installation über die Unraid-Vorlage (empfohlen)

### Vorlage einmalig hinzufügen

Im Unraid-Terminal (oben rechts das `>_`-Symbol):

```bash
wget -O /boot/config/plugins/dockerMan/templates-user/my-security-globe.xml \
  https://raw.githubusercontent.com/hflocki/security-globe/main/unraid/security-globe.xml
```

Damit liegt die Vorlage bei deinen eigenen Vorlagen (*User templates*) und bleibt auch nach einem
Neustart erhalten (sie liegt auf dem USB-Stick).

Alternativ kannst du unter **Docker → Template repositories** `https://github.com/hflocki/security-globe`
eintragen. Unraid erkennt Repositories mit nur einer Vorlage aber nicht immer zuverlässig – der
`wget`-Weg funktioniert immer.

### Container anlegen

1. **Docker → Add Container**
2. Docker-Seite neu laden, dann bei **Template** unter **User templates** den Eintrag **security-globe** wählen
3. Felder ausfüllen:

| Feld | Wert |
|---|---|
| Network Type | `Custom: br0` |
| Fixed IP address | `192.168.1.10` |
| Data | `/mnt/user/appdata/security-globe` (so lassen) |
| AdGuard URL | `http://192.168.1.2` (Port anhängen, falls nicht 80) |
| AdGuard user / password | deine AdGuard-Zugangsdaten |
| UniFi URL | `https://192.168.1.1` (leer lassen ohne UniFi) |
| UniFi API key | dein lokaler Key |
| Home country | `DE` |
| Language | `de` – oder leer, dann folgt die Seite der Browsersprache |

4. **Apply** – Unraid lädt das fertige Image von GitHub und startet den Container.

Die Seite öffnest du über das Container-Icon → **WebUI** oder direkt unter `http://192.168.1.10:8088`.

### Updates

Unraid zeigt neue Versionen unter **Docker** an („update ready“) – **Apply update** reicht.
Wird nichts angezeigt: unten auf **Check for Updates** klicken; notfalls in der Advanced View
**force update** beim Container.

Neue Versionen entstehen, wenn im Repository ein Tag wie `v1.0.2` gepusht wird – GitHub baut dann
automatisch ein neues Image (siehe *Actions*).

## 6. Alternative: Docker Compose (aus dem Quellcode bauen)

Nur nötig, wenn du selbst am Code arbeiten willst.

```bash
cd /mnt/user/appdata
git clone https://github.com/hflocki/security-globe.git
cd security-globe
cp .env.example .env && nano .env
cp docker-compose.br0.yml docker-compose.yml   # bei br0; IP in der Datei anpassen
docker compose up -d --build
```

Im Compose Manager: *Add New Stack* → Name `security-globe` → *Advanced* → Stack Directory
`/mnt/user/appdata/security-globe` → *Compose Up* → Autostart an.

Achtung: Der Compose Manager baut das Image bei *Compose Up* **nicht** neu. Nach `git pull` immer
`docker compose build --no-cache && docker compose up -d --force-recreate`.

## 7. Prüfen

```bash
docker logs security-globe
```

So sieht es aus, wenn alles läuft:

```
INFO GeoIP database updated (2026-12)
INFO Country shapes downloaded
INFO Listening on port 8088, reading http://192.168.1.2
INFO Reading blocked flows from https://192.168.1.1
INFO 500 new queries
INFO UniFi: 3271 new blocked flows
INFO 12 new queries
```

Danach kommen alle 30 Sekunden neue Anfragen und jede Minute neue Blockierungen dazu.

Fallstrick: Vom Unraid-Terminal aus erreichst du die br0-IP des Containers nicht – vom PC oder Handy
aus schon. Test im Container selbst:

```bash
docker exec security-globe python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8088/api/world').status)"
```

## 8. Bedienung

Die Farben auf der Karte:

| Farbe | Bedeutung |
|---|---|
| Grün | Erlaubte Anfrage – AdGuard hat sie durchgelassen |
| Lila | Erlaubte Anfrage an einen großen Cloud-/CDN-Anbieter (Amazon, Google, Cloudflare …) |
| Orange, gestrichelt | Von AdGuard blockierte Anfrage |
| Rot | Vom UniFi-Gateway blockierte Verbindung, ein- und ausgehend |

Blockierte AdGuard-Anfragen haben keine echte Antwort (`0.0.0.0`). Damit sie trotzdem einem Land
zugeordnet werden können, löst Security Globe die Domain einmal über einen öffentlichen DNS-Server
auf (Feld *Blocked resolver*, Standard `1.1.1.1`) und merkt sich das Ergebnis 6 Stunden. Leer lassen,
wenn du das nicht möchtest – dann erscheinen blockierte Anfragen nur in den Listen, nicht auf der Karte.

- **AdGuard öffnen / UniFi öffnen** oben rechts – öffnen die jeweilige Weboberfläche in einem neuen Tab.
  Ziel änderbar über *AdGuard link* / *UniFi link* in der Vorlage (erweiterte Ansicht), `-` blendet einen Knopf aus.
### Cloud/CDN und Ignorierliste

GeoIP zeigt bei großen Cloud-Anbietern oft nur ein nahes Rechenzentrum oder einen Testpunkt –
`prod.diagnostic.networking.aws.dev` z. B. sind Verbindungstests von Amazon-Geräten, die absichtlich
AWS-Standorte auf der ganzen Welt anfragen. Security Globe erkennt solche Netze am Netzbetreiber (ASN)
und zeigt sie **lila** als *Cloud/CDN*. Mit dem Knopf *Cloud/CDN* blendest du sie aus und siehst nur
noch die „echten“ Ziele.

In der Vorlage (erweiterte Ansicht):

- **Cloud ASNs** – weitere Netze als Cloud behandeln, z. B. `24940,16276` (Hetzner, OVH). Die großen
  Anbieter sind schon eingebaut.
- **Ignore domains** – Domains komplett weglassen, durch Komma getrennt, gilt auch für Subdomains:
  z. B. `aws.dev,connectivitycheck.gstatic.com,captive.apple.com`

Hinweis: Die Netzbetreiber-Zuordnung gilt für neu gesammelte Anfragen. Ältere Einträge (vor dem
Update) zählen bis zum Ablauf von `KEEP_HOURS` noch als „Erlaubt“.

- **Flach / Globus** oben rechts in der Kartenkarte
- **Erlaubt / Cloud/CDN / Blockiert (AdGuard) / Blockiert (UniFi)** – Bögen ein- und ausblenden
- **Sprache**, **Alle Geräte** und **1 h … 48 h** oben rechts
- Über ein Land fahren zeigt Details, ein Klick in der Länderliste zoomt hin
- Ziehen und Mausrad zum Verschieben und Zoomen

## 9. In Home Assistant einbinden

### Als Dashboard in der Seitenleiste

1. **Einstellungen → Dashboards → Dashboard hinzufügen**
2. **Webseite** wählen
3. URL: `http://192.168.1.10:8088`
4. Titel `Security Globe`, Icon `mdi:earth`, **In Seitenleiste anzeigen** an
5. **Erstellen**

Alternativ in einem vorhandenen Dashboard eine **Webseiten-Karte** mit derselben URL hinzufügen.
Für eine bestimmte Ansicht kannst du die Sprache fest einstellen, indem du sie einmal im Menü der
Seite auswählst – sie wird im Browser gemerkt.

**Bleibt die Fläche leer?** Dann öffnest du Home Assistant vermutlich über **https** (Nabu Casa,
Reverse-Proxy). Browser blockieren eine http-Seite in einer https-Seite. Lösungen:

- Zu Hause Home Assistant über `http://<ha-ip>:8123` öffnen, oder
- Security Globe ebenfalls per https bereitstellen, z. B. mit dem Nginx Proxy Manager
  (Proxy Host → Ziel `http://192.168.1.10:8088`, SSL-Zertifikat dazu) und diese https-Adresse im
  Dashboard eintragen.

Läuft Home Assistant auf einem anderen Gerät als Unraid (z. B. einem Pi), erreicht es die br0-IP ohne
Weiteres. Läuft es als VM oder Container auf demselben Unraid, gilt das br0-Thema aus Abschnitt 4.

### Als Sensoren (für Automationen)

In der `configuration.yaml`:

```yaml
rest:
  - resource: http://192.168.1.10:8088/api/world?hours=24
    scan_interval: 300
    sensor:
      - name: "Security Globe Länder"
        value_template: "{{ value_json.totals.countries }}"
        icon: mdi:earth
      - name: "Security Globe Anfragen"
        value_template: "{{ value_json.totals.queries }}"
        unit_of_measurement: "Anfragen"
      - name: "Security Globe Blockiert von außen"
        value_template: "{{ value_json.totals.blocks_in }}"
        unit_of_measurement: "Verbindungen"
        icon: mdi:shield-alert
      - name: "Security Globe Blockiert nach außen"
        value_template: "{{ value_json.totals.blocks_out }}"
        unit_of_measurement: "Verbindungen"
        icon: mdi:shield-alert-outline
```

Home Assistant neu starten. Die Werte gelten für die letzten 24 Stunden.

Beispiel-Automation: Benachrichtigung, wenn eigene Geräte auffällig oft blockiert werden.

```yaml
automation:
  - alias: "Security Globe: viele ausgehende Blockierungen"
    trigger:
      - platform: numeric_state
        entity_id: sensor.security_globe_blockiert_nach_aussen
        above: 500
    action:
      - service: notify.notify
        data:
          message: "Mehr als 500 ausgehende Verbindungen in 24 h blockiert – ein Gerät fragt Gesperrtes an."
```

## 10. Fehlersuche

| Symptom | Ursache | Lösung |
|---|---|---|
| `No route to host` im Log | br0-Thema | Abschnitt 4 |
| `401 Unauthorized` bei AdGuard | Benutzer/Passwort falsch | Container bearbeiten, Werte prüfen |
| `UniFi poll failed: 401` | API-Key falsch oder aus dem Site Manager | lokalen Key neu anlegen (Abschnitt 3) |
| Seite zeigt nur Striche | Browser lädt alte Version | `Strg+Shift+R` |
| Kaum Länder außer DE/NL/IE | große Anbieter antworten aus nahen Rechenzentren | normal |
| Gerät fehlt | nutzt nicht AdGuard als DNS | DHCP-DNS in UniFi prüfen |
| Nur IPs statt Namen | Reverse-DNS in AdGuard aus | Abschnitt 2 |
| HA-Dashboard leer | http-Seite in https-HA | Abschnitt 9 |

Die Browser-Konsole (`F12` → *Konsole*) zeigt Fehler der Seite.

## 11. Sicherheit

- Die Seite hat **kein Login** – nur im Heimnetz oder über VPN (z. B. Tailscale) nutzen, nie per
  Portweiterleitung ins Internet stellen.
- Das AdGuard-Protokoll ist praktisch der Browserverlauf aller Personen im Haushalt; Security Globe
  speichert es nur lokal und nur für `KEEP_HOURS` (Standard 48 h).
- Passwort und API-Key gehören nie ins Git-Repository – nur in die Container-Einstellungen bzw. die
  `.env`.
