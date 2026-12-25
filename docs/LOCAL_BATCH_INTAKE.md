# Daten hochladen und einen Shadow-Batch ausführen

## Was der Upload verarbeitet

Der operative Batch erzeugt keine Personen und keine Ereignisse. Er verarbeitet ausschließlich
Dateien, die über die Upload-Seite oder direkt im privaten `inbox/` des Systems bereitgestellt
wurden. Der Testdatensatz unter `examples/upload/` ist eine **separate Beispieldatei** und
wird von keinem Dienst automatisch geladen.

Die fünf Eingaben sind:

| Datei | Format | Inhalt |
| --- | --- | --- |
| Personen / Signale | `.jsonl` oder `.csv` | Eine pseudonymisierte Person je Zeile. `subject_id` hat die Form `sub_` plus 16 Hex-Zeichen. Einwilligung und Double-Opt-in sind echte boolesche Werte. |
| Ereignisse | `.jsonl` oder `.csv`, optional | `subject_id`, `event_type`, `observed_at` und `value` mit `merchant_id` oder `offer_id`. |
| Händlerregister | `.json` | `merchants` gemäß `config/merchants.json`; enthält die vom System empfohlenen Händler. |
| Angebotskatalog | `.json` | `catalog_version` und `offers` gemäß `config/offer_catalog.example.json`. Die referenzierten Händler müssen im hochgeladenen Händlerregister stehen. |
| Kampagne | `.json` | `campaign_id`, Zielkategorie, erlaubte Methoden, Kanäle und `mode: "shadow"`; Vorlage `examples/upload/campaign.json`. `run_id` und `run_timestamp` erzeugt der Runner für jeden Upload selbst. |

CSV-Zellen mit Listen oder Objekten müssen gültiges JSON enthalten. `consent` und
`double_opt_in_confirmed` müssen boolesch sein, `channels_available` eine Liste von
Kanalnamen. Kauf- und Angebotsereignisse benötigen `merchant_id` oder `offer_id` sowie
einen Zeitstempel mit Zeitzone. Direkte Identitätsfelder
wie `email`, `customer_id` oder `account_id` werden abgelehnt. Das System prüft zusätzlich
E-Mail-Muster, eindeutige Subject-IDs und Ereignisbezüge. Diese technische Prüfung kann
synthetische von echten Daten nicht beweisen; die Datenklasse wird explizit gewählt.

## Lokaler Test auf dem Entwicklungsrechner

Gorse muss unter `http://127.0.0.1:8088` laufen. `GORSE_API_KEY` muss im Prozess-Environment
gesetzt sein; den Schlüssel nicht in die Shell-History oder in Git schreiben. Im Repo:

```sh
python3 -m src.local_batch_intake
```

Dann `http://127.0.0.1:8766/` öffnen. Die vier Beispieldateien lassen sich auch
direkt auf dieser Seite herunterladen; sie werden erst verarbeitet, wenn sie
anschließend ausdrücklich ausgewählt und hochgeladen werden:

1. `examples/upload/rows.jsonl` als Personen-Datei auswählen.
2. `config/merchants.json` als Händlerregister und
   `config/offer_catalog.example.json` als Angebotskatalog auswählen.
3. `examples/upload/campaign.json` als Kampagne auswählen. Ereignisse können zunächst leer
   bleiben, weil die Beispieldatei Kaufereignisse bereits in `observations` enthält.
4. **Synthetische Testdaten** wählen und **Dateien prüfen und speichern** klicken.
5. Die zurückgegebene `upload_id`, Zeilenzahl und SHA-256-Prüfsummen prüfen.
6. **Shadow-Lauf starten** klicken. Nach `completed` den **Prüfbericht ansehen** und bei Bedarf
   **Entscheidungen herunterladen**. `hold`, `partial`, `aborted` und `error` sind keine
   erfolgreichen Läufe.

`completed` bestätigt die technische Verarbeitung. Der Prüfbericht kann zugleich
`review_status: hold` zeigen, etwa weil noch keine Wirksamkeitsschätzung mit
Konfidenzintervall vorliegt. Das ist keine Freigabe für eine Live-Ansprache.

Der lokale Server bindet ausschließlich an `127.0.0.1:8766`. Pro Anfrage gelten 10 MB und
10.000 Personen-/Ereigniszeilen. Er prüft Origin und ein pro Prozess erzeugtes Formular-Token.
Die Dateien liegen mit restriktiven Rechten in `vault/local_intake/inbox/<upload_id>/`,
Entscheidungen in `vault/local_intake/output/`, Status in `vault/local_intake/status/` und
Decision-Log/Sync-State in `vault/local_intake/vault/`. Der Bericht ist
`<upload_id>.decisions.jsonl.review.md`. Der Upload allein sendet nichts an Gorse;
erst der ausdrücklich gestartete Shadow-Lauf synchronisiert und fragt Empfehlungen ab.

## Serverbetrieb und spätere echte Daten

Auf dem Linux-Server startet `nudge-intake.service` denselben Upload-Dienst mit
`--state-root /srv/nudge-engine`. Der Port 8766 wird **nicht** im Internet veröffentlicht.
Der Betreiber erreicht ihn über den freigegebenen SSH-/VPN-Zugang, etwa mit einem
SSH-Tunnel `ssh -L 8766:127.0.0.1:8766 <freigegebener-user>@<server>` und öffnet danach
`http://127.0.0.1:8766/` auf dem eigenen Rechner. Die hochgeladenen Dateien landen auf
dem verschlüsselten dauerhaften Speicher des Servers unter `/srv/nudge-engine/inbox/`.
Der Batch läuft auf diesem Server und verbindet sich lokal mit Gorse.

Für größere Exporte steht derselbe Workflow ohne Browser-Grenze zur Verfügung. Der Betreiber
richtet ein **separates, verschlüsseltes** SFTP-Eingangsverzeichnis für berechtigte Uploadnutzer
ein. Darin liegt pro Lieferung ein Ordner mit den kanonischen Dateinamen `rows.jsonl` oder
`rows.csv`, optional `events.jsonl`/`events.csv`, dazu `merchants.json`, `catalog.json`
und `config.json`.
Der `nudge-engine`-Nutzer benötigt Leserechte auf diese Eingangsdateien, aber Uploadnutzer
erhalten keinen Zugriff auf `/srv/nudge-engine/inbox`, `vault` oder `output`.
Nach dem verschlüsselten Transfer registriert der Betreiber die Lieferung:

```sh
sudo -u nudge-engine /usr/bin/python3.12 \
  /opt/nudge-engine/current/deploy/server/register_uploaded_files.py \
  --source-dir /srv/nudge-incoming/<lieferung> \
  --state-root /srv/nudge-engine --classification synthetic
```

Die Registrierung kopiert Dateien mit restriktiven Rechten auf den dauerhaften Speicher,
prüft sie zeilenweise und veröffentlicht sie erst nach vollständiger Prüfung atomar im
`inbox/`. Sie akzeptiert höchstens 100.000 Personen, 250.000 externe Ereignisse und
500 MB je Datei. Auch diese Uploads erscheinen in der Browser-Liste und werden mit dem
gleichen Shadow-Runner verarbeitet. Für echte Daten heißt die Klassifikation `real` und
die Registrierung benötigt zusätzlich `--allow-real-staging`; ohne den dateigebundenen
G2/G4-Gate-Nachweis kann der Runner sie nicht verarbeiten.

`nudge-batch.service` verarbeitet auf Wunsch alle noch nicht ausgeführten Uploads;
`nudge-batch.timer` kann nach Abnahme täglich 02:00 Europe/Vienna starten. Der Upload-Knopf
startet einen einzelnen Shadow-Lauf sofort. Beide Wege verwenden
`deploy/server/run_uploaded_batch.py`. Ein Dateilock verhindert überlappende Läufe.

Echte Kundendaten werden zunächst durch `nudge-intake.service` abgelehnt. Erst nach
nachgewiesener Consent-Anbindung G2, G4-Identitätsprüfung **des vollständigen Exports**,
verschlüsseltem Speicher, produktiven Secrets, authentifiziertem Zugang und persistentem
Audit-Speicher kann der Betreiber `--allow-real-staging` für den Dienst freischalten.
Vor dem Shadow-Lauf ist zusätzlich eine geschützte, dateigebundene Freigabe unter
`/etc/nudge-engine/real-data-gate.json` nötig:

```json
{
  "status": "approved",
  "g2_consent_binding": true,
  "g4_full_export_identity_check": true,
  "encrypted_storage": true,
  "production_secrets": true,
  "authenticated_access": true,
  "persistent_audit": true,
  "evidence_ref": "freigegebener Prüfbericht im Audit-Speicher",
  "expires_at": "2027-01-01T00:00:00Z",
  "rows_sha256": "SHA-256 aus dem Upload-Manifest",
  "events_sha256": null
}
```

Die Datei muss für den Batchnutzer lesbar, aber für diesen nicht schreibbar sein
(`root:nudge-engine`, Modus `0640`). Die Hashes binden die Freigabe an exakt die
hochgeladenen Dateien. Ein Dateiname oder ein gesetztes Boolean-Feld ersetzt keine
fachliche G2-/G4-Prüfung. Für Live-Ansprache bleibt Gate G3 zusätzlich erforderlich;
dieser Upload-Workflow lässt ausschließlich `shadow` zu.

Die konkrete Abbildung eines Kundendatenexports auf dieses Schema und die Anbindung der
separaten Consent-Datenbank sind noch quellspezifische Integrationsarbeiten. Vorliegen
müssen ein anonymisiertes Exportbeispiel und die Feldbeschreibung. Bis dahin ist der
Server standardmäßig auf synthetische Uploads begrenzt.
