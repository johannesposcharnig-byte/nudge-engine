# Codex Kickoff Prompt (Implementierung, Session 1: Phasen 0 bis 3b)

Den Text unterhalb der Linie als erste Nachricht an Codex (oder Sonnet) senden.
Arbeitsverzeichnis muss `Behavioral Recommender Engine/` sein.

---

Du implementierst die Architektur-Spezifikation
`docs/ARCHITECTURE_SPEC_RECOMMENDER_FRAMING_V1.md` (Version 1.3) in diesem
Repository. Die Spezifikation wurde von einem stärkeren Modell erstellt und
vom Betreiber freigegeben. **Du triffst keine Architekturentscheidungen.**
Alles, was du bauen sollst, steht dort mit Dateinamen, Signaturen,
Reason-Codes, Akzeptanzkriterien und Testnamen.

## Lies zuerst, in dieser Reihenfolge

1. Abschnitt 0 der Spezifikation (Leseanleitung) vollständig.
2. Abschnitt 7 (Bauplan): Phasen 0, 1, 2, 3, 3b. Nur diese Phasen sind Gegenstand dieser Session.
3. Die Abschnitte, auf die diese Phasen verweisen: 2.1 bis 2.8, 3.5, 4.5, 4.11, Anhänge A, B, C.
4. Den bestehenden Code, den du änderst, **bevor** du ihn änderst: `src/reward.py`, `src/behavioral_methods.py`, `src/behavioral_heuristics.py`, `src/simulation.py`, `src/analysis_service.py`, `src/adaptation.py`, `src/offline_learning.py`, `src/input_adapters.py`, `src/pii_vault.py`, `src/data_contracts.py`, und die zugehörigen Tests in `tests/`.

## Verbindliche Regeln

- **Keine eigenen Entscheidungen.** Wenn die Spezifikation an einer Stelle unvollständig, widersprüchlich oder nicht umsetzbar ist, **stoppe die betroffene Phase**, beschreibe das Problem mit Abschnittsnummer und Zitat, und frage. Rate nicht, ergänze nichts "sinnvoll", wähle keinen Default.
- **Keine Zahl erfinden oder verändern.** Jede Konstante mit Label `[EXPERT_PRIOR]`, `[STRUKTUR]` oder `[ENGINEERING]` wird exakt übernommen. Anhang C enthält Pin-Werte, die deine Implementierung auf vier Nachkommastellen treffen muss.
- **Nur Standardbibliothek.** Keine neuen Abhängigkeiten, kein pytest, kein requests, kein numpy. Tests laufen mit `python3 -m unittest discover -s tests`. Python 3.12.
- **Bestehende Suite bleibt grün.** Vor deiner ersten Änderung: Suite laufen lassen und die Zahl der Tests notieren (Stand: 281, alle grün). Nach jedem Schritt erneut. Ein Test darf nur dann geändert werden, wenn die Spezifikation das ausdrücklich sagt (Phase 2, Schritt 8 nennt die genauen Tests und die genauen Kontextänderungen).
- **Nicht anfassen:** `src/security.py`, `src/claim_permissions.py`, `src/customer_models.py`, `src/ocean.py`, der V2-Layer (`domain_v2.py`, `behavioral_math.py`, `behavioral_state.py`, `pattern_detection.py`, `case_builder.py`). `src/pii_vault.py` und `src/approval.py` nur additiv (neue Funktionen, keine Änderung bestehender).
- **Die Spezifikation selbst änderst du nicht.** Auch keine Tippfehler. Abweichungen meldest du.
- **Ein Commit pro Schritt** aus dem Bauplan, Commit-Message: `phase<N>: <Schrittbeschreibung aus der Spezifikation>`. Vor dem Commit: Suite grün.
- **Nach jeder Phase**: `rsync -a --delete` der Verzeichnisse `src/`, `tests/`, `docs/`, `scripts/`, `config/` nach `../Nudge Engine/docs` bzw. die entsprechenden Zielverzeichnisse unter `../Nudge Engine/` (nie `.git`). Danach `diff -rq` beider Kopien für diese Verzeichnisse ausführen und das Ergebnis im Phasenbericht zeigen.

## Reihenfolge in dieser Session

Phase 0 → Phase 1 → Phase 2 → Phase 3 → Phase 3b. Phase 2 ist die größte
und riskanteste; beginne sie erst, wenn Phase 0 und 1 committet sind. Phase 3
und 3b sind von Phase 2 unabhängig, laufen aber nach ihr, damit der
Golden-Snapshot v3 vor den Batch-Tests existiert.

**Stoppe nach Phase 3b.** Phasen 4 bis 7 sind Gegenstand einer zweiten
Session, nachdem der Betreiber die Ableitungstabelle 3.5 geprüft hat (Gate G1).

## Phasenbericht (nach jeder Phase, als Markdown in deiner Antwort)

```
## Phase <N> abgeschlossen
- Commits: <Liste mit Hash und Message>
- Neue/geänderte Dateien: <Liste>
- Akzeptanzkriterien dieser Phase: <AC-Nummern> -> je "grün" oder "nicht umgesetzt, weil ..."
- Testlauf: <letzte 3 Zeilen der unittest-Ausgabe, inkl. Anzahl Tests>
- Abweichungen von der Spezifikation: "keine" oder Liste mit Abschnittsnummer und Begründung
- Offene Fragen an den Betreiber: "keine" oder Liste
- Sync-Prüfung: Ausgabe von diff -rq
```

Ein Phasenbericht mit "nicht umgesetzt" ohne Begründung, oder mit einer
Abweichung, die nicht als Frage formuliert ist, gilt als nicht abgeschlossen.

## Besondere Hinweise, damit du nicht in bekannte Fallen läufst

- Phase 1: `student_t_ppf` und `welch_degrees_of_freedom` aus Anhang A wörtlich übernehmen. Prüfe `grep -rn normal_approximation src tests`, bevor du `ci_method` änderst.
- Phase 2: `FIT_SCORE_COEFFICIENTS` wird ersetzt, nicht ergänzt. `_scale()` wandert nach `behavioral_methods.py` und wird aus `behavioral_heuristics.py` importiert. Der Tie-Break nach Registry-Reihenfolge ist zu testen (`test_equal_reward_tie_breaks_by_registry_order`). Die drei in Schritt 8 genannten Kontextänderungen an bestehenden Tests sind die einzigen erlaubten Teständerungen. Die neuen `DecisionConstants` (Anhang B) tragen exakt die heutigen Werte.
- Phase 2: `reward_calibrated` bekommt **keinen** Default `True` mehr. Suche alle Stellen: `grep -rn reward_calibrated src tests`.
- Phase 3: `MAX_POLICY_ROWS` wird zu `REPORT_ROW_LIMIT`; die Verarbeitung hat keine Obergrenze mehr. Der 100 000-Zeilen-Test läuft nur mit `NUDGE_SCALE_TESTS=1`.
- Phase 3b: Der Signal-Builder liefert nicht ableitbare Signale **gar nicht** (kein `None`, kein `0.0`). Die Pin-Werte in `tests/fixtures/signal_builder_pins.json` rechnest du nach Tabelle 3.5 von Hand aus und dokumentierst die Rechnung im Feld `derivation_notes`. `verify_identity_stability` kennt keine Toleranz.
- Überall: Reason-Codes exakt wie in der Spezifikation geschrieben. Sie werden später maschinell gegen das Betriebshandbuch geprüft.

Beginne jetzt mit dem Lesen nach der Reihenfolge oben. Deine erste Antwort
enthält: die Testanzahl der unveränderten Suite, eine Liste der Stellen, an
denen du die Spezifikation für die Phasen 0 bis 3b als unklar oder
widersprüchlich ansiehst (oder "keine"), und dann den Beginn von Phase 0.
