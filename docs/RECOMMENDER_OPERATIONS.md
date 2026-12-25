# Gorse: Betrieb des Recommender-Layers

## Voraussetzungen

- Gorse, PostgreSQL und Redis laufen ausschließlich in der Infrastruktur des Auftraggebers. Die Compose-Volumes `postgres_data`, `redis_data` und `gorse_data` müssen auf verschlüsseltem Speicher liegen.
- `GORSE_API_KEY`, `GORSE_DB_PASSWORD`, `GORSE_DATA_STORE` (PostgreSQL-DSN mit URL-kodiertem Passwort) und der `vault_secret` kommen aus dem Secret-Store des Auftraggebers. Keine dieser Angaben gehört in Git oder in Kampagnen-Config. `GORSE_API_KEY` wird durch Compose als `GORSE_SERVER_API_KEY` an Gorse gereicht.
- `GORSE_DATA_STORE` zeigt im Compose-Netz auf `postgres:5432/gorse` und nutzt denselben Datenbanknutzer und dasselbe Passwort wie `GORSE_DB_PASSWORD` (DSN-Form `postgres://gorse:<url-kodiertes-passwort>@postgres:5432/gorse?sslmode=disable`).
- Der externe `GORSE_BASE_URL` zeigt über HTTPS auf einen Reverse Proxy mit Zertifikat des Auftraggebers. Der Compose-Port `127.0.0.1:8088` ist nur lokal erreichbar. Ein direkter externer HTTP-Zugriff ist ausgeschlossen.
- Echte Daten dürfen erst nach der Consent-Anbindung aus `DATA_FIELD_VERIFICATION_100K.md`, dem Identitäts-Check G4 auf dem vollständigen Export und der freigegebenen Infrastruktur in einen Shadow-Lauf. Live-Ausspielung wartet zusätzlich auf G3. Der Upload- und Freigabeweg steht in `docs/LOCAL_BATCH_INTAKE.md`.

## Start und Health

Im Verzeichnis `deploy/gorse/` nach Bereitstellung der Secret-Store-Umgebung:

```sh
docker compose config --quiet
docker compose up -d
docker compose ps
```

Der Health-Endpunkt ist `GET /api/health/ready` auf dem konfigurierten `GORSE_BASE_URL`, authentifiziert mit `X-API-Key`. `GorseClient.ready()` prüft ihn vor jedem Batch. Bei fehlender Bereitschaft hält der Batch mit `recommender_unavailable` und schreibt keine Entscheidungen.

## Sync und Batch

Die Eingabedatei enthält pseudonymisierte `subject_id`-Werte. Nur Zeilen mit `consent: true` und `double_opt_in_confirmed: true` werden vom CLI synchronisiert. Ist das Profiling-Gate in der Governance-Policy aktiviert, ist zusätzlich `consent_recommender_profiling: true` nötig. Die Ereignisse für `purchase` können als `observations`/`events` in den Zeilen oder separat über `--events` als JSONL/CSV vorliegen. Der getrennte Ereignisstrom wird anhand der synchronisierten User-IDs gefiltert. Weder Beträge noch Freitext werden an Gorse gesendet.

```sh
GORSE_BASE_URL=https://gorse.example.invalid GORSE_API_KEY=... \
python3 scripts/run_batch.py --provider gorse --rows /path/to/analytics.jsonl \
  --events /path/to/events.jsonl --merchants /path/to/merchants.json \
  --catalog /path/to/offer_catalog.json \
  --config /path/to/campaign.json --out /path/to/decisions.jsonl \
  --decision-log /path/to/decision_log.json
```

Vor `attach()` werden Users, Merchant-Items und Feedback synchronisiert. `vault/recommender_sync_state.json` protokolliert `key_version` und `sync_completed_at`; das Ergebnis wird am Kandidatenbericht gestempelt. Gorse trainiert asynchron. Discovery-Empfehlungen können bis zum nächsten Trainingszyklus auf dem Stand des Vorlaufs sein.

`positive_feedback_ttl = 365` in `deploy/gorse/config.toml` entspricht `governance_policy.retention.gorse_feedback_days`. Bei einer Policy-Änderung muss der Betreiber beide Werte zusammen aktualisieren.

## Schlüsselrotation und vollständiger Re-Sync

Eine neue `subject_key_version` ändert pseudonymisierte User-IDs. Der Adapter verweigert einen Sync, solange `vault/recommender_sync_state.json` noch die alte Version enthält. Für die Rotation: Gorse-Schreibzugriffe anhalten, die Gorse-Datenbank und den Cache nach dem freigegebenen Löschverfahren vollständig leeren, alle User-IDs mit dem neuen `vault_secret`/der neuen Version erzeugen, erst dann den alten Sync-State archivieren und den vollständigen Sync erneut ausführen. Den State nicht isoliert löschen, solange alte Gorse-User oder Feedbacks existieren.

## Katalog und Löschung

Gorse-Items sind Merchants aus dem für den Lauf bereitgestellten Händlerregister (beim direkten CLI ohne `--merchants` weiterhin `config/merchants.json`), keine Angebote. Nach einem CSV-/JSON-Katalogupdate lädt der nächste Batch den Angebotskatalog neu; Merchant-Empfehlungen werden dann auf die aktuell gültigen Angebote erweitert. Das benötigt kein Neutraining. Änderungen am Merchant-Register selbst werden beim nächsten Sync übertragen; inaktive Merchants werden ausgeblendet. Sensible Kategorien gelangen weder als Items noch als Feedback nach Gorse.

`scripts/erase_subject.py` löscht die Feedbacks eines Users und den User in Gorse sowie lokale Outcomes und Zugriffe. Den Löschbericht und einen möglichen `remote_error` prüfen; bei Remote-Fehler den Vorgang nach Behebung wiederholen.

## Abnahme

Die Mock-Tests laufen mit `python3 -m unittest discover -s tests`. Der echte AC18-Roundtrip wird nur mit `GORSE_BASE_URL` und `GORSE_API_KEY` gegen eine gestartete Gorse-Instanz ausgeführt. Er verwendet ausschließlich synthetische IDs, Merchants und `purchase`-Ereignisse. Das Ergebnis und die eingesetzte Gorse-Version gehören ins Abnahmeprotokoll.

Der lokale Roundtrip vom 2026-10-23 ist in `docs/PHASE5_ACCEPTANCE_2026-10-23.md` protokolliert.

Der geplante Einzelserverbetrieb beginnt mit hochgeladenen synthetischen Daten und ist in `docs/SERVER_PILOT_RUNBOOK.md` beschrieben. Er verwendet die zusätzliche Compose-Datei unter `deploy/server/`, getrennte persistente Verzeichnisse sowie systemd-Dienste für Upload, Batch, Health und Backup.
