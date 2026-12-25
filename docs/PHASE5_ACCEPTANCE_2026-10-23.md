# Phase 5: lokales Gorse-Abnahmeprotokoll

Datum: 2026-10-23 (Europe/Vienna)

Implementierungs-Commit: `a21ddd5 phase5: Gorse-Adapter und Betriebskonfiguration`

## Testumgebung

- Lokaler Docker-Dienst: `zhenghaoz/gorse-in-one:0.5.2` auf `127.0.0.1:8088`.
- Begleitdienste: PostgreSQL 16 und Redis Stack Server.
- API-Key wurde ausschließlich innerhalb des Testprozesses aus der Containerumgebung übernommen; er wurde weder ausgegeben noch in eine Datei geschrieben.
- Der AC18-Test verwendete ausschließlich synthetische `subject_id`-Werte und die Beispiel-Händler aus `config/merchants.json`.

## Ergebnis

- `tests.test_gorse_integration.GorseIntegrationTests.test_roundtrip_against_live_gorse`: **OK**. Synchronisiert wurden 3 Nutzer, 2 Merchant-Items und 4 `purchase`-Feedbacks. `user_has_feedback()` war für einen Nutzer wahr; `recommend()` lieferte höchstens `K_m=5` Händler aus dem Merchant-Register; die Kandidaten-Expansion lieferte nur Angebote aus dem Katalog.
- Gesamte Suite mit `GORSE_BASE_URL` und `GORSE_API_KEY` im Testprozess: **377 Tests in 43,753 s, OK (1 übersprungen)**. Der einzige Skip ist der gesondert aktivierbare 100k-Skalierungstest (`NUDGE_SCALE_TESTS`). AC18 wurde in diesem Lauf ausgeführt.
- Gate G2 ist in `docs/DATA_FIELD_VERIFICATION_100K.md` dokumentiert. Die Abnahme hier belegt den technischen lokalen Roundtrip mit synthetischen Daten.

Die produktive Freigabe und Gate G3 sind nicht Gegenstand dieses Protokolls.
