# Deploy 3.1.0 auf webtool.dav-kempten.de

Stand der Vorbereitung: 04.12.2026. Auf der Platte liegt `90883ef` (git pull am 02.12.),
**geladen** ist aber noch `6209b19`: uwsgi läuft seit 25.11., dramatiq seit 20.11.
Datenbank auf 0055, Frontend 3.0.1.

## Schon erledigt (04.12.2026)

- **Backup** auf dem Server: `~/backups/webtool-vor-0056-0064-20261204-132829.dump`
  (1,9 MB). Wird zwischen Backup und Deploy viel gepflegt, vorher ein frisches ziehen.
- **Generalprobe** mit dieser Sicherung in einer eigenen lokalen Datenbank: 0056–0064
  laufen durch, `manage.py check` ohne Befund. 0065 kam erst danach in den Umfang und ist
  nur durch die Tests abgedeckt (legt die erste Preisliste an, falls keine existiert). Danach:
  1 Satzstand in `server_claimrates`, 69 Touren mit `youth_on_tour`, `server_feature` leer
  (alle Beta-Schalter aus). Probe-DB und lokale Kopie der Sicherung sind gelöscht.
- `git fetch` auf dem Server: kennt origin/develop = `90883ef`. Der Rest kommt erst
  nach dem Push.
- uwsgi-Log der letzten zwei Tage ohne Fehler.

## Umfang

`develop` mit dem Release-Commit 3.1.0 (auf `e5012eb`), also alles seit 3.0.1 einschließlich Kletterschul-Abrechnung (0065) und Handy-Ansichten.

| Was | Commits / Dateien |
|---|---|
| Beta-Schalter | 0afe539, Migration 0056 |
| Abrechnung einreichen, Team, Blanko, IBAN | 392dd35 … 10e56a0, 0057, 0058 |
| Events eigener Bereich | 7a41c86, 5e8d4be |
| Jugend, Gruppe on Tour | 41a27f6, 59fa9db, 80da6b4, bd3b9a2, 0059–0061 |
| Buchung getrennt öffnen | 90883ef (`enable_tour_booking`, `enable_instruction_booking`) |
| Abrechnungs-Schreibtisch, Belege, Sätze | 6a6bb64 … 3ffb684, 0062–0064 |
| npm-Sicherheitspatches | 819af20 (nur Build-Werkzeuge) |
| Kletterschule, Dashboard neu, Handy | c1897be … e5012eb, 0065 |

## Was der Server braucht

- **Migrationen 0056–0065**, davon mit Daten: 0060 (Jugend-Zusatzkategorien),
  0062 (Backfill der eingereichten Abrechnungen, auf dem Server noch keine),
  0064 (erster Stand der Abrechnungssätze, gültig ab 01.08.2025), 0065 (erste Preisliste der Kletterschule).
- **Pillow**: neu in `pyproject.toml`, im `venv312` schon vorhanden (13.0.0, geprüft 04.12.).
- **Ghostscript** (`/usr/bin/gs`) und **pdflatex**: vorhanden. `claim.tex` nutzt seit
  2b27ac6 (live seit 25.11.) dieselben Pakete.
- **Settings**: nichts in der Umgebung nötig. `CLAIM_RECIPIENTS` steht in `base.py`
  (kurse@ + Administrator in der Testphase).
- Keine neuen Systemdienste, keine neuen Cronjobs. Die neuen Buchungs-Befehle laufen
  von Hand (`--dry-run` zum Ansehen).

> **Achtung:** Der Server hat schon den Code von 90883ef, aber die Migrationen
> 0056–0060 fehlen. Bis zum Deploy **uwsgi nicht neu starten**. Ein Neustart würde
> Code laden, der Tabellen erwartet, die es noch nicht gibt.

## Ablauf

### Lokal

1. Kletter-Arbeit fertig oder beiseite. Nur committete Stände gehen raus.
2. Release-Commit: `npm version 3.1.0 --no-git-tag-version`, Eintrag `3.1.0` in
   `src/app/release-notes.ts` (Entwurf unten).
3. `docker compose exec web pytest` und `npm test` grün.
4. `git push origin develop`.
5. `npm run package` → `dist/webtool-frontend-v3.1.0-<datum>.zip`.

### Server (SSH sparsam: höchstens zwei Verbindungen in ein paar Minuten)

Eine Verbindung, alles in einem Rutsch:

```bash
ssh webtool
cd ~/WebTool3
# frisches Backup, falls seit dem 04.12. gepflegt wurde
umask 077 && /usr/lib/postgresql/17/bin/pg_dump -w -d webtool -Fc --no-owner --no-privileges \
  -f ~/backups/webtool-vor-0056-0065-$(date +%Y%m%d-%H%M%S).dump
git fetch origin && git merge --ff-only origin/develop
git log -1 --oneline                       # Release 3.1.0
cd webtool
eval "$(grep '^env = ' /etc/uwsgi/sites/client_api.ini | sed "s/^env = \(.*\)$/export '\1'/")"
~/WebTool3/venv312/bin/python -c "import PIL; print(PIL.__version__)"
~/WebTool3/venv312/bin/python manage.py migrate --plan | tail -12
~/WebTool3/venv312/bin/python manage.py migrate
~/WebTool3/venv312/bin/python manage.py check
sudo -n systemctl restart uwsgi webtool-dramatiq
systemctl is-active uwsgi webtool-dramatiq
```

Danach das ZIP in den Web-Root entpacken (macht der Nutzer).

### Prüfen

- Anmelden (Geschäftsstelle und Trainer-Testkonto), Dashboard, Fußzeile zeigt 3.1.0.
- Admin: „Abrechnung → Abrechnungssätze“ zeigt den Stand ab 01.08.2025.
- Beta-Karte (nur Administratoren): „Abrechnung“, „Jugend“, „Gruppe on Tour“, alle aus.
- Abrechnung als Administrator einschalten und eine Testabrechnung bis zum PDF mit
  Beleg durchspielen (pdflatex + gs auf TeX Live 2022). Danach Schalter wieder so
  stellen, wie entschieden.
- `journalctl -u uwsgi -n 50` ohne Tracebacks.

### Zurück, falls nötig

```bash
sudo -n systemctl stop uwsgi webtool-dramatiq
cd ~/WebTool3 && git reset --hard 6209b19   # der Stand, der bis zum Deploy geladen war
/usr/lib/postgresql/17/bin/pg_restore -w -d webtool --clean --if-exists --no-owner \
  --no-privileges ~/backups/webtool-vor-0056-0065-<stamp>.dump
sudo -n systemctl start uwsgi webtool-dramatiq
```

Frontend: das Verzeichnis `frontend_new_v3.0.1` liegt noch im Web-Root.

## Nach dem Deploy

- Im Admin Jugendgruppen markieren, Bedarfe „Jugend on Tour“ anlegen.
- Beta-Schalter einschalten, sobald freigegeben.
- Merge nach `master` (Release 3.1.0), damit die Dependabot-Alerts zugehen; die
  Dependabot-PRs #73–#76 im Web schließen.
- Offen bei der Abrechnung: Anerkennung durch Schatzmeister/Vorstand, danach den
  Administrator aus `CLAIM_RECIPIENTS` nehmen.

## Beta-Schalter zum Release

Nur „Abrechnung“ an (Entscheidung 04.12.2026). „Jugend“ und „Gruppe on Tour“ bleiben aus.
Die Release-Notes stehen in `webtool/frontend/src/app/release-notes.ts`.
