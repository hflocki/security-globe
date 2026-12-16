# Security Globe auf Unraid – Schritt für Schritt

Diese Anleitung richtet Security Globe auf einem Unraid-Server ein, auf dem AdGuard Home bereits als
Docker-Container läuft. Die IP-Adressen sind Beispiele – ersetze sie durch deine eigenen.

| Beispiel | Bedeutung |
|---|---|
| `192.168.1.1` | UniFi-Gateway |
| `192.168.1.2` | AdGuard Home (eigene IP im Netz `br0`) |
| `192.168.1.10` | Security Globe (freie IP, außerhalb des DHCP-Bereichs) |

---

## 1. Voraussetzungen

- Unraid mit Docker
- Plugin **Docker Compose Manager** (Community Apps → „Compose Manager“)
- AdGuard Home läuft und du kennst Adresse, Benutzer und Passwort der Weboberfläche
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
**Settings → Networks → (Netz) → DHCP → DNS Server** auf *Manual* stellen und nur die AdGuard-IP
eintragen. Geräte, die nicht gefiltert werden sollen, schaltest du in AdGuard pro Client frei
(*Globale Einstellungen verwenden* aus, *Anfragen filtern* aus).

## 3. UniFi-API-Key anlegen (optional)

In UniFi Network: **Settings → Control Plane → Integrations → Create API Key**.
Direkt erreichbar unter `https://192.168.1.1/network/default/integrations/`.

- Mit dem **Owner-Konto** anmelden, sonst fehlt der Menüpunkt
- Den Key sofort kopieren – er wird nur einmal angezeigt
- Es muss ein **lokaler** Key sein, nicht einer aus dem Site Manager (unifi.ui.com)

Hinweis: Ohne CyberSecure-Abo protokolliert UniFi nur **blockierte** Verbindungen. Genau die zeigt
Security Globe als rote Bögen; die erlaubten Verbindungen kommen über AdGuard.

## 4. Dateien auf den Server holen

Im Unraid-Terminal:

```bash
cd /mnt/user/appdata
git clone https://github.com/hflocki/security-globe.git
cd security-globe
cp .env.example .env
nano .env
```

## 5. `.env` ausfüllen

```ini
ADGUARD_URL=http://192.168.1.2
ADGUARD_USER=admin
ADGUARD_PASS=dein-passwort

UNIFI_URL=https://192.168.1.1
UNIFI_API_KEY=dein-api-key
UNIFI_SITE=default
UNIFI_VERIFY_TLS=false

HOME_COUNTRY=DE
```

- Läuft AdGuard nicht auf Port 80, den Port anhängen: `http://192.168.1.2:3000`
- Ohne UniFi die beiden `UNIFI_`-Zeilen leer lassen
- Speichern mit `Strg+O`, `Enter`, `Strg+X`

## 6. Das br0-Problem verstehen

Läuft AdGuard bei dir im Netz **br0** mit eigener IP, kann ein normaler Container auf demselben
Unraid-Server diese IP **nicht erreichen**. Im Log steht dann:

```
WARNING Poll failed: ... [Errno 113] No route to host
```

Das ist eine Eigenheit von macvlan unter Docker, kein Fehler von Security Globe. Es gibt zwei Wege –
such dir einen aus.

### Weg A: Host-Zugriff erlauben (für alle Container)

1. **Settings → Docker** → oben **Enable Docker** auf *No*, **Apply** (alle Container stoppen kurz)
2. Oben rechts die **Advanced View** einschalten
3. **Host access to custom networks** auf *Enabled*
4. **Enable Docker** wieder auf *Yes*, **Apply**

Danach funktioniert die normale `docker-compose.yml`; die Seite ist unter
`http://<unraid-ip>:8088` erreichbar.

### Weg B: Security Globe ebenfalls in br0 (empfohlen, wenn du A nicht willst)

1. Prüfe, ob die gewünschte IP frei ist: `ping 192.168.1.10` – keine Antwort heißt frei.
   Am besten außerhalb des DHCP-Bereichs wählen oder in UniFi reservieren.
2. In `docker-compose.br0.yml` die IP bei `ipv4_address` anpassen.
3. Die Datei als Haupt-Compose-Datei verwenden:
   ```bash
   cp docker-compose.br0.yml docker-compose.yml
   ```

Die Seite ist dann unter `http://192.168.1.10:8088` erreichbar.

> Achtung, Fallstrick: Vom Unraid-Host selbst (Terminal) erreichst du die br0-IP ebenfalls nicht.
> `curl http://192.168.1.10:8088` im Unraid-Terminal schlägt fehl – vom PC oder Handy aus geht es.
> Zum Testen im Container: `docker exec security-globe python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8088/api/world').status)"`

## 7. Im Compose Manager anlegen

1. **Docker** → ganz unten **Compose** → **Add New Stack**
2. Name: `security-globe`
3. **Advanced** → **Stack Directory**: `/mnt/user/appdata/security-globe`
4. Beim Stack über das Zahnrad **Edit Stack → Compose File** prüfen, ob die richtige Datei drinsteht
   (bei Weg B mit dem `networks: br0`-Block)
5. **Compose Up** – beim ersten Mal wird das Image gebaut (ca. 1 Minute)
6. **Autostart** einschalten

## 8. Prüfen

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

## 9. Bedienung

- **Flat / Globe** oben rechts in der Kartenkarte
- **Anfragen / Blockiert** – Bögen ein- und ausblenden
- **1 h … 48 h** und **Alle Geräte** oben rechts
- Über ein Land fahren zeigt Details, ein Klick in der Länderliste zoomt hin
- Ziehen und Mausrad zum Verschieben und Zoomen

## 10. Aktualisieren

```bash
cd /mnt/user/appdata/security-globe
git pull
docker compose build --no-cache
docker compose up -d --force-recreate
```

Wichtig: Der Compose Manager baut das Image bei *Compose Up* **nicht** neu. Nach einem Update immer
`build` ausführen, sonst läuft die alte Version weiter. Prüfen kannst du die laufende Version mit
`docker exec security-globe head -3 /app/app.py`.

Deine `.env` und der Ordner `data/` bleiben bei `git pull` erhalten (beide sind in `.gitignore`).

## 11. Fehlersuche

| Symptom | Ursache | Lösung |
|---|---|---|
| `No route to host` im Log | br0-Problem | Abschnitt 6 |
| `401 Unauthorized` bei AdGuard | Benutzer/Passwort falsch | `.env` prüfen, Container neu starten |
| `UniFi poll failed: 401` | API-Key falsch oder aus dem Site Manager | lokalen Key neu anlegen (Abschnitt 3) |
| Seite zeigt nur Striche, Globus ohne Länder | Browser lädt alte Version | `Strg+Shift+R`; ggf. Image neu bauen (Abschnitt 10) |
| Kaum Länder außer DE/NL/IE | große Anbieter antworten aus nahen Rechenzentren | normal |
| Gerät fehlt | nutzt nicht AdGuard als DNS | DHCP-DNS in UniFi prüfen |
| Nur IPs statt Namen | Reverse-DNS in AdGuard aus | Abschnitt 2 |

Die Browser-Konsole (`F12` → *Konsole*) zeigt Fehler der Seite.

## 12. Sicherheit

- Die Seite hat **kein Login** – nur im Heimnetz oder über VPN (z. B. Tailscale) nutzen, nie per
  Portweiterleitung ins Internet stellen.
- Das AdGuard-Protokoll ist praktisch der Browserverlauf aller Personen im Haushalt; Security Globe
  speichert es nur lokal und nur für `KEEP_HOURS` (Standard 48 h).
- Die `.env` mit Passwort und API-Key gehört nie ins Git-Repository.
