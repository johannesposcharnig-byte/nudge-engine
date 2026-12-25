# Datenfeld-Verifikation (Gate G2)

Geprüft am: 2026-10-19

| Feld | Status | Anmerkung |
|---|---|---|
| `consent` | Vorhanden, nicht angebunden | Liegt in separater Datenbank; Integration/Datenabgleich in die Haupt-Kundendaten noch nötig vor Phase 5 mit echten Daten. |
| `consent_recommender_profiling` | Nicht vorhanden | Bewusst nicht erforderlich — Gate bleibt deaktiviert (Double-Opt-in-Filterung passiert vorgelagert, siehe Runde-2-Entscheidung Nr. 14). |
| `vulnerability_flag` | Nicht vorhanden | Altersprüfung (18+) implizit über Produktzugang gegeben, deckt aber nur Minderjährigkeit ab, nicht finanzielle Vulnerabilität. Feld bleibt bewusst leer — System behandelt unbekannten Status konservativ (`no_action`). |

**Konsequenz für Phase 5:** Ohne angebundenes `consent`-Feld bekommt aktuell technisch niemand eine aktive Ansprache (alle `no_action`). Die Datenbank-Anbindung für `consent` ist damit faktisch ein Blocker vor einem echten Livegang mit echten Kunden — nicht für den Start von Phase 5 selbst (die läuft ja zunächst nur mit synthetischen Daten, siehe Gate G3).

**Hinweis:** Dieser Stand ist nicht endgültig. Alle drei Felder können jederzeit nachträglich ergänzt/angebunden werden, ohne dass die Architektur geändert werden muss — diese Datei wird dann einfach aktualisiert.
