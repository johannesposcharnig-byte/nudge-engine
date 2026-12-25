# Einzelserver-Pilot: lokale technische Abnahme

Datum: 2026-10-23 (Europe/Vienna). Testdaten waren vollständig synthetisch. Der Zielserver des Auftraggebers wurde nicht verändert.

## Getestete Konfiguration

- `deploy/gorse/docker-compose.yml` plus `deploy/server/docker-compose.server.yml` mit getrennten Bind-Mounts und Loopback-Port 18088.
- Gorse `0.5.2`, PostgreSQL `16.15`, Redis Stack Server mit Redis `7.4.7`. Alle drei Images sind in Compose per Multi-Arch-Digest festgesetzt.
- Der erste Start deckte zwei Fehler der alten Repo-Konfiguration auf: Gorse 0.5.2 verlangte `recommend.ranker.recommenders`; einfaches `redis:7` hatte den für Gorse nötigen Befehl `FT._LIST` nicht. Die korrigierte Konfiguration verwendet `recommenders = ["collaborative"]` und Redis Stack Server.

## Ergebnisse

| Prüfung | Ergebnis |
|---|---|
| AC18 gegen isolierten Stack | Bestanden; 3 synthetische Nutzer, 2 Merchants, 4 Purchases |
| Zwei Shadow-Batches | Je 30/30 Entscheidungen, `completed`, 0 Kandidatenabruf-Fehler; 2 abgeschlossene Shadow-Läufe in der Laufhistorie |
| Gorse nicht erreichbar | `hold`, Prozess-Exit 2, Entscheidungsdatei 0 Byte |
| Gorse-Neustart | Danach Health-Prüfung wieder `ok` |
| Backup | PostgreSQL-Dump und Batchdateien mit `age` verschlüsselt; `age` 1.3.2 lokal nur für den Test in `/private/tmp`, SHA-256 gegen den [veröffentlichten Releasewert](https://github.com/FiloSottile/age/releases/tag/v1.3.2) geprüft |
| Restore in zweiten isolierten Stack | `pg_restore` Exit 0; Feedback eines wiederhergestellten Nutzers vorhanden; 2 Shadow-Läufe erhalten; neuer Batch `completed` |
| Release-Rollback | Atomischer Symlink-Wechsel alt → neu → alt im Test bestanden |
| Gesamte Testsuite | Mit Test-Gorse: 381 Tests, OK, 1 Skip (separat aktivierbarer 100k-Test), AC18 enthalten. Nach der abschließenden Monitoring-Ergänzung lokal erneut: 381 Tests, OK, 2 Skips (AC18 ohne Test-Stack und 100k-Test) |
| Statische Prüfung | Python-Compile, Compose-Konfiguration und `git diff --check` erfolgreich |

## Noch auf dem Zielserver abzunehmen

Linux-/systemd-Units, verschlüsselte Mounts, Firewall/VPN, Secret-Store-Zulieferung, Alarmweiterleitung und die off-host Backupkopie können lokal nicht nachgewiesen werden. Batch- und Backuptimer bleiben bis zu dieser Abnahme deaktiviert. Echte Kundendaten und Live-Ansprache bleiben an die Gates aus `docs/SERVER_PILOT_RUNBOOK.md` gebunden.
