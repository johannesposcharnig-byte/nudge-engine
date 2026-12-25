# Einzelserver-Pilot: Gorse und hochgeladene Batchdateien

Der erste Pilot verwendet ausschließlich hochgeladene synthetische Dateien. `src/api.py` und das Dashboard werden nicht als Serverdienst gestartet. Ein Linux-Server des Auftraggebers betreibt Gorse 0.5.2, PostgreSQL 16, Redis Stack Server mit Redis 7 und Python 3.12. Gorse benötigt die Search-Funktionen von Redis Stack; ein einfaches `redis:7` startet mit dieser Gorse-Version nicht. Die technische Freigabe dieses Piloten ist keine Freigabe für echte Kundendaten oder Live-Ansprache. Die Upload-Bedienung steht in `docs/LOCAL_BATCH_INTAKE.md`.

## 1. Host und Verzeichnisse

- SSH nur über den freigegebenen Verwaltungszugang/VPN; Firewall ohne eingehende Gorse-, PostgreSQL- oder Redis-Ports. Gorse bindet auf `127.0.0.1:8088`.
- `/srv/nudge-engine` und `/srv/nudge-backups` liegen auf verschlüsseltem, dauerhaftem Speicher; das Backup-Verzeichnis liegt auf einem getrennten Volume und wird off-host kopiert. Alle drei Gorse-Datenverzeichnisse sind Bind-Mounts unter `/srv/nudge-engine/gorse-data`.
- Docker Engine mit Compose-Plugin, `/usr/bin/python3.12` und `age` bereitstellen. Ein eigener Systemnutzer `nudge-engine` erhält **keinen** Docker-Socket-Zugriff.
- Code als unveränderliches Release unter `/opt/nudge-engine/releases/<commit>` ablegen; `/opt/nudge-engine/current` zeigt auf die freigegebene Version. `/srv/nudge-engine` ist das feste Arbeitsverzeichnis und bleibt bei Updates erhalten.

Beispiel für die Erstanlage als Administrator:

```sh
useradd --system --home-dir /srv/nudge-engine --shell /usr/sbin/nologin nudge-engine
install -d -o nudge-engine -g nudge-engine -m 0700 /srv/nudge-engine
install -d -o nudge-engine -g nudge-engine -m 0700 /srv/nudge-engine/inbox /srv/nudge-engine/output /srv/nudge-engine/work /srv/nudge-engine/vault /srv/nudge-engine/status /srv/nudge-engine/locks
install -d -o root -g root -m 0700 /srv/nudge-engine/gorse-data /srv/nudge-backups /etc/nudge-engine
```

Die Unterordner `postgres`, `redis`, `gorse` in `gorse-data` legt Compose beim ersten Start an. Nach dem Start nicht rekursiv auf den Batchnutzer umstellen: PostgreSQL und Redis verwalten ihre eigenen Dateibesitzer.

## 2. Zugangsdaten und Stack

`/etc/nudge-engine/gorse.env` enthält `GORSE_API_KEY`, `GORSE_DB_PASSWORD`, `GORSE_DATA_STORE`, `GORSE_DATA_ROOT=/srv/nudge-engine/gorse-data` und `GORSE_HOST_PORT=8088` gemäß `deploy/server/gorse.env.example`. `GORSE_DATA_STORE` nutzt im Compose-Netz `postgres:5432` und dasselbe URL-kodierte Passwort wie `GORSE_DB_PASSWORD`. Datei: `root:root`, Modus `0600`. `/etc/nudge-engine/batch.env` enthält denselben Gorse-API-Key, Datei `root:nudge-engine`, Modus `0640`. Die Werte werden vom Secret-Store des Auftraggebers geliefert; Compose übergibt sie derzeit als Container-Umgebungsvariablen, sodass Docker-Administratoren Zugriff auf sie haben. Docker-Administrationsrechte sind entsprechend zu beschränken.

Der öffentliche `age`-Empfänger steht als eine Zeile in `/etc/nudge-engine/backup-recipient.txt`. Der private Entschlüsselungsschlüssel bleibt außerhalb des Servers beim Betreiber.

```sh
cd /opt/nudge-engine/current
docker compose --env-file /etc/nudge-engine/gorse.env -p nudge-gorse -f deploy/gorse/docker-compose.yml -f deploy/server/docker-compose.server.yml config --quiet
docker compose --env-file /etc/nudge-engine/gorse.env -p nudge-gorse -f deploy/gorse/docker-compose.yml -f deploy/server/docker-compose.server.yml up -d
docker compose --env-file /etc/nudge-engine/gorse.env -p nudge-gorse -f deploy/gorse/docker-compose.yml -f deploy/server/docker-compose.server.yml ps
```

`docker compose config` kann Zugangsdaten ausgeben; nur `--quiet` für Prüfungen verwenden und die Ausgabe nicht in Tickets oder Logs übernehmen. Der Batch verbindet sich ausschließlich mit `http://127.0.0.1:8088`. Die Compose-Datei veröffentlicht keine Datenbankports.

## 3. Batch und Zeitplan

Die Unit-Dateien aus `deploy/server/` unter `/etc/systemd/system/` installieren und `systemctl daemon-reload` ausführen. Falls ältere `nudge-pilot-batch.service`/`.timer` installiert sind, den Timer vorher deaktivieren und die alten Unit-Dateien entfernen. `nudge-intake.service` bietet die Upload-Seite ausschließlich auf `127.0.0.1:8766` an. Der Batch nimmt nur geprüfte Dateien aus `/srv/nudge-engine/inbox/<upload_id>/`; er erzeugt selbst keine Subjekte oder Ereignisse. `WorkingDirectory=/srv/nudge-engine` hält auch relative `vault/`-Pfade auf dauerhaftem Speicher. Jeder Upload erhält eigene Eingaben, Entscheidungen und einen Bericht; Decision-Log und Laufhistorie bleiben gemeinsam erhalten.

```sh
systemctl enable --now nudge-intake.service
systemctl start nudge-batch.service
systemctl status nudge-batch.service
journalctl -u nudge-batch.service -n 50 --no-pager
cat /srv/nudge-engine/status/latest.json
```

Nur `status=completed` bei Exit-Code 0 gilt als erfolgreicher Lauf. `hold`, `partial`, `aborted`, `error` und `locked` sind Betriebsfehler. Ein Dateilock verhindert parallele Batchläufe; der Backupdienst wartet auf denselben Lock. Der Timer bleibt bis zur Abnahme **deaktiviert**. Danach:

```sh
touch /srv/nudge-engine/status/schedule_enabled
chown nudge-engine:nudge-engine /srv/nudge-engine/status/schedule_enabled
systemctl enable --now nudge-batch.timer
systemctl list-timers nudge-batch.timer
```

Der Timer startet täglich um 02:00 Uhr `Europe/Vienna` und verarbeitet ausstehende Uploads; ein verpasster Termin wird nicht nachgeholt. Vor der Aktivierung zwei abgeschlossene Shadow-Läufe derselben Kampagne im Decision-Log prüfen. Ein Live-Modus ist in diesem Dienst nicht vorgesehen.

## 4. Health, Alarmierung und Backup

`nudge-pilot-health.timer` prüft alle fünf Minuten Containerzustand, PostgreSQL-/Redis-Health, Gorse-Readiness, Neustartzähler, freien Speicher, den letzten Batch, liegengebliebene Uploads und das jüngste Backup. Mit aktiviertem Zeitplan wird ein seit mehr als 36 Stunden unbearbeiteter Upload gemeldet; eine Laufdauer über zwei Stunden ist ebenfalls ein Fehler. Ein fehlendes oder älter als 36 Stunden altes Backup ist ebenfalls ein Fehler. Ein Nicht-Null-Exit von Health-, Batch- oder Backup-Unit muss an die vorhandene Server-Alarmierung angebunden werden; journald allein ist keine Benachrichtigung.

`nudge-pilot-backup.timer` sichert täglich um 03:00 Uhr einen konsistenten PostgreSQL-Dump sowie `vault/`, `inbox/`, `output/`, `work/` und `status/`. `age` verschlüsselt das Archiv vor der dauerhaften Ablage; sieben Sicherungen werden behalten. Redis und der Gorse-Cache sind abgeleitet und werden beim Restore neu aufgebaut. Backupziel, Kopie außerhalb des Hosts und Alter der letzten erfolgreichen Sicherung gehören zusätzlich ins Infrastrukturmonitoring.

```sh
systemctl start nudge-pilot-backup.service
systemctl enable --now nudge-pilot-backup.timer
systemctl start nudge-pilot-health.service
systemctl enable --now nudge-pilot-health.timer
journalctl -u nudge-pilot-health.service -u nudge-pilot-backup.service -n 50 --no-pager
```

Die Backup-Unit läuft als Administrator, weil sie `docker compose exec ... pg_dump` verwendet. Ihre temporären Klartextdateien entstehen auf dem verschlüsselten Backup-Volume und werden nach Verschlüsselung entfernt. Den privaten `age`-Schlüssel dort nicht speichern.

## 5. Update und Rollback

Neue Version zunächst als separates Release ablegen, Tests und `docker compose ... config --quiet` ausführen. Batchtimer stoppen und einen Backup-Lauf abschließen. Dann mit `python3 deploy/server/switch_release.py --release <commit>` den Symlink `/opt/nudge-engine/current` atomar umstellen, den Stack mit dessen Compose-Dateien neu starten, AC18 und einen synthetischen Shadow-Lauf ausführen. Der Befehl gibt den vorherigen Releasepfad aus. Erst nach Erfolg Timer wieder aktivieren. Bei einem Fehler denselben Befehl mit dem vorherigen Release-Namen ausführen und dessen Compose-Version starten. `docker compose down -v` niemals für Update oder Rollback verwenden. Schema- oder Datenmigrationen benötigen vorab einen eigenen Restore-Test.

## 6. Restore-Probe

Die Probe wird auf einer **isolierten** Compose-Projektkennung und getrennten Datenverzeichnissen durchgeführt. Einen Backupstand mit `deploy/server/restore_pilot.py --archive <datei.age> --identity-file <privater-schlüssel> --target <leeres-verschlüsseltes-staging>` entschlüsseln. Das Ziel enthält danach `postgres.dump`, `manifest.json` und `state/`. Die private Identität nur auf dem dafür freigegebenen Restore-Host verwenden.

Anschließend einen zweiten Stack mit `GORSE_DATA_ROOT=<isoliertes-verzeichnis>`, freiem `GORSE_HOST_PORT` und anderer Compose-Projektkennung starten. Den Dump mit `pg_restore -U gorse -d gorse --clean --if-exists` in dessen PostgreSQL einspielen, die fünf `state/`-Unterordner in ein isoliertes Arbeitsverzeichnis kopieren und Gorse-Readiness sowie AC18 prüfen. Danach einen vorher hochgeladenen synthetischen Batch in der isolierten Umgebung ausführen und Decision-Log, Laufhistorie und Sync-State prüfen. Der Restore-Test darf den laufenden Pilot-Stack nicht verändern. Datum, Backupstand und Ergebnis protokollieren.

## 7. Schlüsselrotation und spätere echte Daten

Eine Rotation von `GORSE_API_KEY` erfordert Aktualisierung beider geschützten Env-Dateien und einen Neustart des Gorse-Stacks. Eine Rotation von `subject_key_version`/`vault_secret` ist ein vollständiger Re-Sync nach dem Verfahren in `docs/RECOMMENDER_OPERATIONS.md`; nur den Sync-State zu löschen wäre falsch.

Vor echten Kundendaten: Consent-Feld tatsächlich anbinden (Gate G2), Identitäts-Check G4 auf dem vollständigen Export bestehen, produktiven Secret-Store, authentifizierte Zugriffe und persistenten Audit-Speicher nachweisen. Vor Live-Ansprache zusätzlich Gate G3 abschließen. Die lokale Analyse-API aus `docs/API.md` ist dafür nicht geeignet und wird durch diese Serverdateien nicht veröffentlicht.
