# Architektur-Spezifikation: Recommender-Layer (Gorse) + Framing-Layer (Nudge Engine), Version 1.3 (übergabereif)

> **Status:** Verbindliche Spezifikation für die Umsetzung. Erstellt von Fable 5.1 am
> 2026-10-10 nach Prüfung des tatsächlichen Codes (281 Tests grün, Stand dieses
> Tages), nicht der idealisierten Spezifikationen.
> **Version 1.1 (2026-10-10, gleicher Tag):** Antworten von Johannes zu Abschnitt 8
> eingearbeitet. Neu: Abschnitt 3.5 (Signal-Builder, weil Rohereignis-Historie
> vorliegt), Gorse-Item-Universum = Partner/Locations statt Angebote (4.1),
> Partner-Grenze (4.7), Holdout-Zuweisung (4.8), Kampagnen-Config-Validierung
> (4.9), Phase 3b und zwei harte Gates im Bauplan, Status-Tags in Abschnitt 8.
> Abschnitte 1 und 2 (Diagnose, Formelprüfung) sind unverändert.
> **Version 1.2 (2026-10-11, final):** Zweite Antwortrunde (20 Rückfragen, Abschnitt
> 8 Runde 2) eingearbeitet. Neu: konfigurierbare Governance-Policy (4.10) für
> Stakeholder-, Vulnerabilitäts- und Consent-Logik, harter Identitäts-Check vor
> Pseudonymisierung (4.11), Kontaktgrenze pro Kalendermonat (3.5), zwei
> Einlösewege (3.3, 4.7), Attributionsfenster (4.6), Kanäle und Review-Pack
> (4.5, 4.9). Keine offene Default-Annahme mehr außer den in Abschnitt 8
> als OFFEN markierten Datenfakten, die alle einen festgelegten Platzhalter haben.
> **Version 1.2.1 (2026-10-11):** Katalog-CSV-Import nach Vorlage von Johannes als
> Abschnitt 4.12 in Phase 4 eingearbeitet (R26, AC28 bis AC30), mit den seit 1.1
> verpflichtenden Spalten (`merchant_id`, `partner_id`, `source`, `redemption_mode`)
> und einem gemeinsamen Validator für JSON und CSV.
> **Version 1.2.2 (2026-10-11):** Betriebshandbuch für den Betreiber als
> Liefer-Element von Phase 7 nach Vorlage von Johannes ergänzt (R27, AC31), mit
> mechanischer Prüfung über `scripts/check_runbook.py` und Walkthrough-Protokoll.
> **Version 1.3 (2026-10-11, strategische Gesamtprüfung durch Fable, Abschnitt 8
> Runde 3):** Sieben Befunde behoben: Targeting-Modus Retention/Discovery (4.1,
> Gorse empfiehlt sonst nur unbekannte Merchants), `expected_natural_progress`
> korrigiert (3.5, kein Zielkonflikt mehr für Stammkunden), fehlender Kanal ist
> Blocker statt Fit-Nullung (4.9), Partner-Methodenfreigabe wandert vom
> Kampagnen- in den Policy-Scope (4.10, 4.12), Sicherheitsboden nicht
> konfigurierbarer Konstanten benannt (4.10), Orphan-Zeilen in 4.1 repariert,
> §0 Nr. 4 mit 4.10/4.11 versöhnt. Neu: Double-Opt-in-Review (4.13),
> Löschung und Widerruf (4.14), Content-zu-Outreach-Vertrag mit
> Exposure-Rückfluss (4.15), Shadow-Modus und Anomalie-Flags (4.16), sensible
> Kategorien (4.10). R28 bis R34, AC32 bis AC38.
> **Zielgruppe:** das Implementierungsmodell (Sonnet/Codex) und Johannes als
> fachlicher Reviewer.
> **Eingangsdokumente:** `FABLE_HANDOVER_BRIEFING.md`,
> `RECOMMENDER_ARCHITECTURE_CONCEPT.md`, `FORMULA_AUDIT_FABLE_BRIEFING.md` (Rev. 3),
> `MATHEMATICAL_DECISION_MODEL_V2.md`, `PRODUCT_VISION_V2.md`.

---

## 0. Leseanleitung für das Implementierungsmodell

1. **Du triffst keine Architekturentscheidungen.** Jede offene Stelle ist in
   diesem Dokument entweder entschieden oder in Abschnitt 8 explizit als Frage
   an Johannes markiert. Eine Frage aus Abschnitt 8 blockiert nur die dort
   genannte Phase, nie das gesamte Vorhaben.
2. **Jede Zahl in diesem Dokument trägt ein Label:**
   - `[LIT]` – aus einer zitierten Studie direkt entnommen (sehr selten).
   - `[STRUKTUR]` – strukturelle Entscheidung ohne Zahlenanspruch (z. B.
     "gleiche Gewichte, weil die Literatur keine Relation hergibt").
   - `[EXPERT_PRIOR]` – unkalibrierte Expertenschätzung, versioniert,
     sensitivitätsgetestet, im Output als `expert_prior_not_validated`
     ausgewiesen. Darf nur über den Offline-Learning-Pfad verändert werden.
   - `[ENGINEERING]` – reine Technikkonstante (Batchgröße, Retry-Anzahl).
3. **Arbeite phasenweise nach Abschnitt 7.** Jede Phase hat eine Definition
   of Done und benannte Tests. Eine Phase gilt erst als abgeschlossen, wenn
   alle dort gelisteten Tests grün sind **und** die gesamte bestehende Suite
   (`python3 -m unittest discover -s tests`) weiterhin grün ist.
4. **Verändere nichts, was hier nicht genannt ist.** Insbesondere bleiben
   `security.py`, `claim_permissions.py`, `customer_models.py`, `ocean.py` und
   der gesamte V2-Layer (`domain_v2.py`, `behavioral_math.py`,
   `behavioral_state.py`, `pattern_detection.py`, `case_builder.py`) in ihrer
   bestehenden Logik unangetastet. `pii_vault.py` und `approval.py` dürfen
   **nur additiv** erweitert werden (neue Funktion `verify_identity_stability`
   in 4.11; neue Approval-Scopes `"governance_policy"`, `"double_opt_in_confirmation"`,
   `"subject_erasure"`); keine bestehende Funktion dieser beiden Module ändert
   Signatur oder Verhalten.
5. **Repository (ENTSCHIEDEN, Q12):** `Behavioral Recommender Engine/` ist
   die kanonische Entwicklungskopie. Am Ende jeder Phase werden `src/`,
   `tests/`, `docs/`, `scripts/`, `config/`, `deploy/` nach
   `Nudge Engine/Nudge Engine/` kopiert (`rsync -a --delete` auf genau diese
   Verzeichnisse, nie auf `.git`).
6. **Geschäftskontext (für alle Entscheidungen bindend):** B2B-System. Analysiert
   wird Kaufverhalten über Kategorien und Locations hinweg; Ziel ist, Kunden
   mit wiederkehrendem Verhalten in ähnlichen Kategorien für Gutscheine/Angebote
   bestimmter Partner (z. B. Restaurants) zu identifizieren und anzusprechen.
   Angebote können partnergespeist sein. Partner erhalten nie re-identifizierbare
   Kundendaten (4.7). Aktueller Fall: Konsumenten-Wallet mit direkter
   Plattform-Kommunikation, kein Arbeitgeber als dritte Partei.
7. **Auflage Konfigurierbarkeit (ENTSCHIEDEN, Runde 2 Nr. 1):** Stakeholder-Modell,
   Vulnerabilitäts-Regel und Consent-/Profiling-Gates werden **nicht hartverdrahtet**,
   sondern über eine versionierte Governance-Policy (4.10) konfiguriert, damit die
   Engine später auch für andere Geschäftsmodelle (z. B. Arbeitgeber als Stakeholder)
   einsetzbar ist. Die Policy darf die bestehenden Hard-Gates nur in eine
   **konservativere** Richtung verändern oder explizit mit Freigabedatensatz lockern;
   ohne Policy-Datei gilt die konservativste Einstellung.

---

## 1. Diagnose: Code versus `MATHEMATICAL_DECISION_MODEL_V2.md`

Grundlage: `src/reward.py`, `src/behavioral_methods.py`,
`src/behavioral_heuristics.py`, `src/simulation.py`, `src/analysis_service.py`,
sowie numerische Sonden gegen das synthetische 100-Personen-Sample
(`src/adaptation.py::generate_100_person_adaptation_sample(seed=41)`).

### 1.1 Gesamturteil

Die Architektur ist **nicht neu zu bauen**. Eligibility-Gate, Trennung von
`action_fit` und `effect_evidence`, `no_action` als permanenter Kandidat,
Ranking-Modus im Output, Proxy-Cap, Fail-closed-Haltung und die
Versionierungs-/Kalibrierungsstatus-Felder entsprechen der Spezifikation und
sind korrekt umgesetzt. Die Probleme liegen in **fünf strukturellen Stellen der
Fit-Formeln und des no_action-Vergleichs**, nicht im Aufbau. Sie sind lokal
korrigierbar (Phase 2), ohne Schnittstellen zu brechen.

### 1.2 Abweichungen und Bewertung

| # | Befund (so wie der Code heute ist) | Spec-Bezug | Bewertung | Fix in Phase |
|---|---|---|---|---|
| D1 | **Intercepts in Fit-Scores.** `gain_frame = 0.75 − 0.20·fatigue`, `default = 0.55 + 0.15·friction`, `progress_oriented_default = 0.45 + …`. Ein Intercept ist Fit *ohne* Kontextsignal. Messbar: auf dem 100-Personen-Sample wählt die Engine `gain_frame` in **24 von 100** Fällen; eine Person mit durchweg schwachen Signalen (alle ≤ 0.2) bekommt `gain_frame` mit Reward 0.527 gegen `no_action` 0.41. Das ist "Abwesenheit von Evidenz als Fit", ein in der Spec verbotener Shortcut. | §6 ("Action fit does not mean the action works"), Prohibited Shortcuts | **Problem, muss vor Pilot behoben werden.** | 2 |
| D2 | **Goal-Gradient invertiert.** `progress_feedback = 0.70·activation_gap − 0.15·resistance`. Der zitierte Effekt (Kivetz et al. 2006) besagt: Motivation steigt, je *näher* das Ziel ist. Der Code belohnt die *Entfernung* vom Ziel. Gleiches gilt für `progress_oriented_default`. | §6, Zitat-Konsistenz | **Problem (Richtungsfehler).** | 2 |
| D3 | **Erfundener no_action-Baseline-Default.** `score_action_reward()` injiziert bei fehlendem `no_action_baseline` ein Objekt mit `sample_size=100, ci=[0.35, 0.49]`. Damit passiert `validate_no_action_baseline()` immer, obwohl nichts gemessen wurde. | §9, §11, Prohibited Shortcuts | **Problem (synthetische Evidenz).** | 2 |
| D4 | **`reward_calibrated` defaultet auf `True`** (`person.get("reward_calibrated", True)`). Der Blocker `reward_not_calibrated` kann über den normalen Pfad nie feuern; `agents/statistical.py:79` und `orchestrator.py:963` vertrauen dem Flag. Widerspricht `DECISION_MODEL_VERSION = "…_expert_prior_not_validated"`. | Prohibited Shortcuts ("Calling expert-assigned weights empirically validated") | **Problem (Governance-Lücke).** | 2 |
| D5 | **Terme außerhalb der Spec:** `heuristic_method_bonus` (±0.08) und ein pauschaler `manipulation_penalty = 0.25`. Letzterer zählt Manipulation doppelt (bereits in `risk` mit 0.25·0.75). `uncertainty` steckt in `risk` (0.05) *und* in `uncertainty_penalty` (0.18). `fatigue` wirkt vierfach: Fit-Dämpfer, Risk-Term, no_action-Term, Hard-Gates bei 0.55/0.75. | §8 ("ranking components sum reproducibly to the final score") | **Teilweise Problem.** Bonus und pauschaler Penalty entfernen. Fatigue-Mehrfachzählung ist konservativ-by-design, bleibt, wird aber dokumentiert und im Sensitivitätstest erfasst. | 2 |
| D6 | **`historical_response_fit` und `channel_fit` sind aktionsunabhängig** (`clicked_nudge`, `renewed`, `channel_allowed` sind Personenfelder). Zusammen 0.35 Gewicht, das keine Rangordnung zwischen Aktionen erzeugt, aber die Schwelle gegen `no_action` verschiebt. | §6 (`historical_response_fit` ist als aktionsspezifisch gemeint) | **Akzeptabel für Cold Start, muss dokumentiert werden.** Wird aktionsspezifisch, sobald der Decision-Log (Phase 6) pro `(subject, action)` Outcomes liefert. | 6 |
| D7 | **Dimensionen im no_action-Vergleich.** `U(no_action) = baseline_activation_score − …` (gemessener Aktivierungsgrad) wird mit `cold_start_score = action_fit − …` (dimensionsloser Eignungsindex) verglichen. Beide liegen in [0, 1], bedeuten aber Verschiedenes. Die Spec selbst (§9) legt diese Mischung an. | §9 | **Akzeptabel als explizite "decision-to-test"-Heuristik**, *nachdem* D1 behoben ist (sonst gewinnt der Intercept). Wird als solche benannt, bekommt den in §9 geforderten `margin` (fehlt heute: `delta <= 0`). | 2 |
| D8 | **Signifikanz-Gating des Effektschätzers** in `evidence_based`: der Punktschätzer zählt nur, wenn signifikant. Erzeugt Selektionsverzerrung (Winner's Curse). | §8 | **Akzeptabel**, weil `evidence_based` nur mit genehmigten Experimenten erreichbar ist. Cap einführen (2.8). | 2 |
| D9 | **TIPI-Skala falsch normiert:** `_trait_proxy_fit` teilt `openness` durch 10; TIPI liegt auf 1–7 (`ocean.py:55`). Maximalwert 0.7 statt 1.0. | §4 | **Kleiner Bug**, durch den 10 %-Cap praktisch wirkungslos. | 2 |
| D10 | **z statt t in `ab_mean_difference_ci`.** Welch-SE korrekt, Quantil aus Normalverteilung. Verifiziert: bei n=5 je Arm ist das Intervall 17.7 % zu schmal, bei n=10 7.2 %, bei n=20 3.3 %, bei n=50 1.2 %. | §11 ("Small samples require explicit power/precision warnings") | **Problem für Pilotgrößen < 30 je Arm.** Fix: Welch-t (Anhang A, stdlib, verifiziert). | 1 |
| D11 | **Kontradiktion doppelt gezählt** in `score_pattern()` (`consistency` + separater Penalty). Spec-konform. | §2 | **Akzeptabel**, V2-Layer ist nicht verdrahtet. Entscheidung: bleibt; Kommentar im Code ergänzen, dass dies beabsichtigt konservativ ist. | – |
| D12 | **`MAX_POLICY_ROWS = 25`** ist eine Report-Anzeigegrenze (`_segment_rows`, Markdown-Report), die in die Verarbeitung durchgesickert ist (`_policy_decisions`). | – | **Blocker für 100k**, rein technisch. | 3 |
| D13 | **V2-Layer nicht in `run_analysis()` verdrahtet.** | Migration Plan | **Akzeptabel und für dieses Vorhaben out of scope.** Die Recommender-Integration baut auf dem V1-Runtime auf. | – |
| D14 | **Vokabular-Bruch Gorse ↔ Engine (nicht im Konzeptpapier erkannt).** Gorse rankt *Items* (Coupons/Angebote). `rank_actions_for_person(actions=…)` rankt *Methoden* (`gain_frame`, `simplification` …). Ein Gorse-Output kann daher **nicht** direkt in `actions=` eingespeist werden. | – | **Zentrale Architekturentscheidung, in Abschnitt 3 getroffen:** Entscheidungseinheit wird `(subject_id, offer_id, method)`; Gorse liefert `offer_candidates`, der Angebotskatalog liefert pro Angebot die zulässigen Methoden und angebotsbezogene Signale; erst diese Schnittmenge geht in `actions=`. | 4 |

### 1.3 Was ausdrücklich in Ordnung ist

- `reward_policy_blockers()` setzt `eligible(a)` aus §5 vollständig um.
- `build_effect_evidence()` liefert `null`/`unknown` ohne Daten, nie eine erfundene Zahl.
- Proxy-Cap (10 %) korrekt als `min(w·proxy, 0.10·non_proxy_fit)`.
- `customer_models.py` und `ocean.py::score_tipi()` sind der Maßstab (Primärquelle mit DOI, Consent-Gate, Cap, `low_precision`).
- `claim_permissions.py` entspricht §11 zeilengenau.
- `outcome_store.py`/`offline_learning.py`: korrekter Scaffold, berührt keine Live-Gewichte. Wird in Phase 6 angeschlossen, nicht umgebaut.
- `formulas.py` (CATE/DR-OPE/CUPED): Governance-Checklisten, nicht zu reviewen.

---

## 2. Formelprüfung

### 2.1 Prüfmaßstab

Für jede Formel drei Fragen: (a) Ist die Primärquelle korrekt und belegt sie den
genannten Mechanismus? (b) Beschreibt die Formel den Mechanismus in der
richtigen *Richtung* und mit den richtigen *Signalen*? (c) Gibt die Literatur
die *Zahlen* her?

**Ergebnis zu (c), vorab und ohne Ausnahme:** Keine der zitierten Studien
liefert eine Zahl, aus der sich ein Koeffizient wie `0.75` oder `−0.15`
ableiten ließe. Meta-analytische Effektstärken (z. B. Defaults d ≈ 0.68) sind
Effektgrößen auf Outcome-Ebene, keine Gewichte innerhalb eines
Eignungsindexes. Jede konkrete Zahl in `FIT_SCORE_COEFFICIENTS` ist daher
heute ein Anspruch auf Wissen, das nicht existiert.

**Strukturelle Konsequenz `[STRUKTUR]`:** Wo die Literatur nur *welche*
Signale relevant sind und in *welche Richtung* sie wirken hergibt, verwendet
Version 2 der Fit-Formel **gleiche Gewichte** (uninformativer Prior) und eine
**multiplikative Dämpfung**:

```text
fit_v2(a, x) = clip01( mean(enablers_available(a, x)) * (1 - mean(dampeners(a, x))) )
```

- `enablers`: Signale, die den Mechanismus laut Literatur auslösen. Mindestens
  ein `required` Enabler muss vorhanden sein, sonst `blocked` mit
  `missing_signal:<name>` (bestehende Semantik). `optional` Enabler gehen in
  den Mittelwert ein, wenn vorhanden (bestehende "mean over available"-Logik
  aus `behavioral_math.score_pattern`).
- `dampeners`: Signale, die den Mechanismus laut Literatur abschwächen.
  Fehlende Dampener zählen als 0.
- `gates`: boolesche Vorbedingungen (bleiben wie heute als `required_signals`
  mit `False`→blocked).
- Kein Intercept. Keine Methode erhält Fit ohne Signal.
- Jeder Enabler/Dampener trägt ein individuelles Gewicht, initial `1.0`,
  damit `offline_learning.py` ihn weiterhin einzeln adressieren kann
  (gewichteter Mittelwert; Gewichte normiert).
- Versionsstring: `FIT_SCORE_MODEL_VERSION = "behavioral_fit_v2_equal_weight_prior_not_validated"`.

Messbare Wirkung der Korrektur (gegen das 100-Personen-Sample, nur D1+D2
angewendet, Rest unverändert):

| Auswahl | heute | nach D1+D2 |
|---|---|---|
| no_action | 56 | 57 |
| gain_frame | 24 | 0 |
| goal_setting | 10 | 17 |
| cognitive_ease | 7 | 14 |
| progress_feedback | 0 | 8 |
| transparency_explanation | 3 | 4 |

Die beiden qualitativen Leittests (`cognitive_ease` bei hoher Friktion;
`no_action` schlägt `gain_frame` bei Fatigue 0.72) bleiben grün.

### 2.2 Behavioral Methods: Zitat, Richtung, korrigierte Struktur

Legende: ✓ Zitat korrekt und passend; ✓~ Zitat korrekt, aber Mechanismus-Passung eingeschränkt; ✗ Zitat belegt nicht das Behauptete.

| Methode | Zitat heute | Urteil | Begründung und Ergänzung | `fit_v2`: gates / enablers (required · optional) / dampeners |
|---|---|---|---|---|
| `default` | Samuelson & Zeckhauser 1988; Johnson & Goldstein 2003 | ✓ | Beide korrekt. Ergänzen: Jachimowicz, Duncan, Weber & Johnson (2019), *When and why defaults influence decisions: a meta-analysis of default effects*, Behavioural Public Policy 3(2), 159–186 (d ≈ 0.68, stärkster Effekt im Registry). Der Intercept 0.55 war ein verkappter Effektstärke-Prior; gehört nicht in Fit (siehe 2.4). | gate `default_available` / enablers: `switching_cost_signal` · `friction_signal` (mind. einer) / dampeners: – |
| `cognitive_ease` | Alter & Oppenheimer 2009 | ✓~ | Zitat korrekt (Fluency). `resistance_signal` ist Reaktanz, nicht Fluency; `max(friction, resistance)` koppelt zwei Konstrukte. Dublette zu `simplification` bleibt bestehen (Zusammenlegung in späterer Version prüfen, nicht jetzt: Methoden-Set ist von `adaptation.py` und Tests referenziert). | gates – / enablers: `friction_signal` · `attention_signal` / dampeners: – |
| `simplification` | Iyengar & Lepper 2000 | ✓~ | Zitat belegt *Choice Overload* (Optionsanzahl), nicht Friktionsabbau. Für Friktion/Last: Sweller (1988), *Cognitive load during problem solving*, Cognitive Science 12(2), 257–285. **Wichtig:** Choice Overload ist umstritten: Scheibehenne, Greifeneder & Todd (2010), JCR 37(3), 409–425 finden mittleren Effekt ≈ 0; Chernev, Böckenholt & Goodman (2015), JCP 25(2), 333–358 identifizieren Moderatoren. `option_count` daher nur optional. | gates – / enablers: `friction_signal` · `option_count` / dampeners: – |
| `social_proof` | Cialdini, Reno & Kallgren 1990; Goldstein, Cialdini & Griskevicius 2008 | ✓ | Korrekt. Fehlender Mechanismus-Schutz: **Boomerang-Effekt** – Schultz, Nolan, Cialdini, Goldstein & Griskevicius (2007), Psychological Science 18(5), 429–434: Personen *über* der Norm bewegen sich zur Norm *hinunter*. Neues Gate `subject_below_norm` (bool). Ist es `False` → blocked `norm_boomerang_risk`; fehlt es → blocked `missing_signal:subject_below_norm`. | gates `peer_reference_group_valid`, `subject_below_norm` / enablers: `peer_norm_signal` / dampeners: `resistance_signal` |
| `gain_frame` | Tversky & Kahneman 1981 | ✗ für die Formel | Zitat belegt den Framing-Effekt, nicht "Gain-Frame ist gut bei niedriger Fatigue". Die Framing-Literatur sagt: Gain-Frames für *Präventions-/Adoptionsverhalten*, Loss-Frames für *Detektionsverhalten* (Rothman & Salovey 1997, Psychological Bulletin 121(1), 3–19). Effekt klein: Gallagher & Updegraff (2012), Annals of Behavioral Medicine 43(1), 101–116; O'Keefe & Jensen (2007), Journal of Health Communication 12(7), 623–644. **Intercept 0.75 ist durch nichts gedeckt und machte die Methode zum Universalgewinner (D1).** | gate `target_behavior_type ∈ {prevention, adoption}` (Kampagnen-Config, nicht pro Person) / enablers: `positive_outcome_salience` (Katalog-Signal, 2.5) / dampeners: `fatigue_signal` |
| `loss_frame` | Kahneman & Tversky 1979; Tversky & Kahneman 1981 | ✓ | Korrekt. λ ≈ 2.25 (Tversky & Kahneman 1992, JRU 5(4), 297–323) ist ein `[LIT]`-Wert, aber eine *Bewertungs*asymmetrie, kein Fit-Gewicht; nicht verwenden. Neues Gate `truthful_loss` (Katalog: es gibt einen realen, wahrheitsgemäßen Verlust, z. B. ablaufender Vorteil); Spec §10 verlangt das. Human Review bleibt. | gates `truthful_loss` / enablers: `deadline_pressure` · `loss_salience` / dampeners: `fatigue_signal` |
| `commitment` | Bryan, Karlan & Nelson 2010 | ✓ | Korrekt (Review). Ergänzen: Ashraf, Karlan & Yin (2006), QJE 121(2), 635–672 (Feldevidenz). Nachfrage nach Commitment setzt *sophistizierte* Selbstkontrollprobleme voraus; `activation_gap` ist nur ein grober Proxy. | gates – / enablers: `activation_gap` · `intention_signal` / dampeners: `friction_signal` |
| `reciprocity` | Gouldner 1960 | ✓~ | Zitat korrekt, aber soziologische Theorie, keine Evidenz. Ergänzen: Regan (1971), JESP 7(6), 627–639; Falk (2007), *Gift exchange in the field*, Econometrica 75(5), 1501–1511. **Signal falsch:** Reziprozität wird durch eine *vorab gewährte, unbedingte Leistung* ausgelöst, nicht durch einen Vertrauens-Gap. | gate `unconditional_benefit_given` (Katalog-Signal) / enablers: `unconditional_benefit_given` · `trust_gap_signal` / dampeners: `resistance_signal` |
| `timely_reminder` | O'Donoghue & Rabin 1999; Karlan et al. 2016 | ✓ | Korrekt. Mechanismus-Label präzisieren: Karlan et al. erklären Reminder-Effekte über *begrenzte Aufmerksamkeit*, nicht Present Bias. Reminder sind der kontaktintensivste Mechanismus → zusätzlicher Dampener `recent_exposure_norm`. | gate `trigger_event_available` / enablers: `deadline_pressure` / dampeners: `fatigue_signal`, `recent_exposure_norm` |
| `goal_setting` | Locke & Latham 2002 | ✓ | Korrekt. Spezifische, erreichbare Ziele + Feedback → `goal_feasibility_known` als Gate ist literaturkonform. | gate `goal_feasibility_known` / enablers: `activation_gap` / dampeners: `fatigue_signal` |
| `progress_feedback` | Kivetz, Urminsky & Zheng 2006 | ✓ Zitat, ✗ Richtung | Goal-Gradient: Anstrengung steigt mit *Nähe* zum Ziel. Fit muss mit `progress_made = 1 − activation_gap` steigen (D2). Ergänzen: Nunes & Drèze (2006), *The endowed progress effect*, JCR 32(4), 504–512 (es muss Fortschritt zum Zeigen geben). | gate `activation_gap ≤ 0.85` sonst blocked `no_progress_to_report` / enablers: `progress_made` (abgeleitet) / dampeners: `resistance_signal` |
| `just_in_time_intervention` | Nahum-Shani et al. 2018 | ✓ | Korrekt. JITAI = Zustand der Gelegenheit/Vulnerabilität + Empfänglichkeit; `fatigue` als inverse Empfänglichkeit ist konsistent. | gate `trigger_event_available` / enablers: `deadline_pressure` / dampeners: `fatigue_signal` |
| `transparency_explanation` | Kizilcec 2016 | ✓~ | Korrekt, aber Kizilcec fand einen **nicht-monotonen** Effekt (zu viel Transparenz senkt Vertrauen bei Erwartungsverletzung). Linear in `trust_gap` ist eine Vereinfachung; Content-Agent muss "kurz, konkret" vorgeben. | gates – / enablers: `trust_gap_signal` · `uncertainty_signal` / dampeners: – |
| `progress_oriented_default` | Johnson & Goldstein 2003; Kivetz et al. 2006 | ✓ Zitat, ✗ Richtung | Wie `progress_feedback` (D2) plus Intercept (D1). | gate `default_available`, `activation_gap ≤ 0.85` / enablers: `progress_made` / dampeners: – |
| `personalization` (meta) | Athey & Imbens 2016 | ✓ | Korrekt als statistische Methode gelabelt. Wird nicht gescort. Unverändert. | – |

### 2.3 Heuristiken (`behavioral_heuristics.py`)

Alle 24 Zitate wurden auf Autor/Jahr/Venue/Seiten geprüft. 19 sind korrekt
und passend. Fünf brauchen Änderung:

| Heuristik | Befund | Entscheidung |
|---|---|---|
| `salience_bias` | Taylor & Thompson (1982) ist eine **Kritik** am Vividness-Effekt ("elusive"), kein Beleg dafür. | Zitat ersetzen durch Bordalo, Gennaioli & Shleifer (2013), *Salience and consumer choice*, Journal of Political Economy 121(5), 803–843. `citation_confidence` bleibt `verified_landmark_source`. |
| `decision_fatigue` | Baumeister et al. (1998) Ego Depletion ist in der Multi-Lab-Replikation gescheitert (Hagger et al. 2016, Perspectives on Psychological Science 11(4), 546–573). Danziger et al. (2011) ist methodisch bestritten (Weinshall-Margel & Shapard 2011, PNAS 108(42), E833). **Zudem meint die Engine mit `fatigue_signal` Kontakt-/Nudge-Fatigue, nicht Ego Depletion.** | `citation_confidence` → neuer Wert `"contested_evidence"`. Mechanismus-Label umbenennen in "contact and alert fatigue". Zitate behalten, mit Replikationshinweis im String. Status-Logik unverändert (Fatigue-Gates sind Sicherheitsregeln, keine Effektbehauptung). |
| `attentional_bias` | MacLeod, Mathews & Tata (1986) ist klinische Angstforschung (Dot-Probe), nicht Konsumentenaufmerksamkeit. | In `REFERENCE_ONLY_HEURISTICS` verschieben. Betroffen: `compatible_methods` von `cognitive_ease`, `simplification` verlieren einen Unterstützer; Test `test_behavioral_heuristics.py` anpassen. |
| `normalcy_bias` | Vom Audit bereits als `low_confidence_needs_verification` markiert. Ich bestätige: keine belastbare Primärstudie. | In `REFERENCE_ONLY_HEURISTICS` verschieben. |
| `choice_overload` | Iyengar & Lepper korrekt, aber Effekt meta-analytisch ≈ 0 (Scheibehenne 2010), moderiert (Chernev 2015). | Beide Meta-Analysen als Zitate ergänzen; `citation_confidence` → `"contested_evidence"`. |

Der unweighted mean in `heuristic_support_score()` bleibt (uninformativer
Prior, konsistent mit 2.1). Der Schwellwert `0.65` für `moderate_support`
bleibt `[EXPERT_PRIOR]`. `_scale()` (Werte > 1 durch 10) bleibt, wird aber als
`[ENGINEERING]` kommentiert.

### 2.4 `reward.py`: Gewichte und Struktur (Version `decision_model_v3`)

Keine Studie liefert die Top-Level-Gewichte. Die folgenden Änderungen sind
**strukturell**; die verbleibenden Zahlen bleiben `[EXPERT_PRIOR]` und werden
durch den Sensitivitätstest (Anhang B) abgesichert.

| Element | heute | Version 3 | Label |
|---|---|---|---|
| `ActionFitWeights` | 0.40 / 0.15 / 0.10 / 0.10 / 0.25, proxy 0.10, contradiction 0.35 | unverändert | `[EXPERT_PRIOR]` |
| `RiskWeights.uncertainty` | 0.05 | **entfällt** (Doppelzählung D5). Neu: autonomy 0.10, manipulation 0.25, vulnerability 0.30, fatigue 0.25, social_pressure 0.10 (Summe 1.0). Vulnerabilität ist ohnehin Hard-Gate. | `[STRUKTUR]` + `[EXPERT_PRIOR]` |
| `heuristic_method_bonus` | ±0.08 additiv | **entfällt** aus dem Score. Heuristik-Kompatibilität wirkt bereits über `current_state_fit`. Funktion bleibt für Reporting erhalten. | `[STRUKTUR]` |
| `manipulation_penalty` | 0.25 pauschal | **entfällt** (bereits in `risk.manipulation`). | `[STRUKTUR]` |
| `DecisionWeights.no_action_margin` | nicht vorhanden (`delta <= 0`) | **neu: 0.05.** Aktion gewinnt nur bei `reward − no_action_utility ≥ margin`. | `[EXPERT_PRIOR]` |
| `DecisionWeights.evidence_effect_cap` | kein Cap | **neu: 0.25.** `expected_effect_utility = min(estimate, cap)`; Estimate muss in Outcome-Skala [0, 1] liegen, sonst `evidence_scale_invalid` → cold_start. | `[EXPERT_PRIOR]` |
| `estimate_no_action_utility` | `baseline − delay − 0.05·max(fatigue, vuln)` | `unresolved_risk = 0.05 · max(fatigue, vulnerability, recent_exposure_norm)`; `recent_exposure_norm = min(1, recent_nudge_count / frequency_cap)`. Vergleich wird im Output als `comparison_type: "decision_to_test_index"` benannt (D7). | `[STRUKTUR]` |
| `reward_calibrated` | Default `True` | **kein Default.** Wert kommt aus `config.decision_model.calibration_acknowledged: bool`. Fehlt er oder ist `False` → Blocker `calibration_not_acknowledged`. Output trägt `calibration_status` (`"expert_prior_acknowledged"` oder später `"calibrated:<version>"`). | `[STRUKTUR]` |
| `no_action_baseline` | erfundener Default | **kein Default.** Quelle ist `config.no_action_baseline` (kampagnenweit, gemessen). Fehlt sie: `baseline_status="unmeasured"`, **kein Blocker im Modus `cold_start`**, aber Blocker `no_action_baseline_required` im Modus `evidence_based`. `validate_no_action_baseline()` unverändert. | `[STRUKTUR]` |
| `_trait_proxy_fit` | `openness / 10` | `openness / 7.0` | Bugfix |
| `DECISION_MODEL_VERSION` | `decision_model_v2_expert_prior_not_validated` | `decision_model_v3_expert_prior_not_validated` | – |

### 2.5 Neue Signale (Herkunft festgelegt)

| Signal | Typ | Quelle | Ableitung |
|---|---|---|---|
| `progress_made` | float [0,1] | abgeleitet | `1 − activation_gap`, nur wenn `activation_gap` vorhanden |
| `recent_exposure_norm` | float [0,1] | abgeleitet | `min(1, recent_nudge_count / frequency_cap)`; fehlt `recent_nudge_count` → 0 |
| `subject_below_norm` | bool | Signal-Builder (3.5) | Person unter Median der Referenzgruppe; fehlt → `social_proof` blocked |
| `target_behavior_type` | enum `prevention`/`adoption`/`detection`/`other` | Kampagnen-Config | Operator setzt pro Lauf |
| `positive_outcome_salience` | float [0,1] | **Angebotskatalog** (3.3) | pro Offer gepflegt |
| `truthful_loss` | bool | Angebotskatalog | pro Offer |
| `unconditional_benefit_given` | bool | Angebotskatalog | pro Offer |
| `deadline_pressure` | float [0,1] | Angebotskatalog **oder** Person | Offer-Wert überschreibt Personenwert, falls Offer einen hat |
| `default_available`, `trigger_event_available` | bool | Angebotskatalog oder Person | wie `deadline_pressure` |
| `loss_salience`, `switching_cost_signal`, `option_count`, `attention_signal`, `intention_signal`, `uncertainty_signal` | vorhanden in Heuristiken / optional | Person | unverändert; **Verfügbarkeit aus Transaktionsdaten siehe 3.5** (die meisten sind dort nicht ableitbar und bleiben absent) |

Seit Version 1.1 gilt: Personensignale werden nicht vom Operator als
Signalvektor geliefert, sondern vom Signal-Builder (3.5) aus der
Rohereignis-Historie abgeleitet. Nur `consent`, `consent_recommender_profiling`,
`vulnerability_flag` und `preference_categories` kommen unverändert aus dem CRM.

### 2.6 Die verbindliche `FIT_SCORE_SPEC_V2`-Tabelle (Code-Form)

```python
@dataclass(frozen=True)
class FitSpec:
    gates: tuple[str, ...]                 # bool-Signale; False/fehlend -> blocked
    required_enablers: tuple[str, ...]     # mind. einer vorhanden, sonst blocked
    optional_enablers: tuple[str, ...]
    dampeners: tuple[str, ...]
    enabler_weights: dict[str, float]      # default 1.0 je Signal, von offline_learning adressierbar
    dampener_weights: dict[str, float]     # default 1.0 je Signal
    extra_block_rules: tuple[str, ...]     # Namen vordefinierter Regeln, siehe unten

FIT_SCORE_SPEC_V2: dict[str, FitSpec] = {
    "default":                   FitSpec(("default_available",), ("switching_cost_signal", "friction_signal"), (), (), ...),
    "cognitive_ease":            FitSpec((), ("friction_signal",), ("attention_signal",), (), ...),
    "simplification":            FitSpec((), ("friction_signal",), ("option_count",), (), ...),
    "social_proof":              FitSpec(("peer_reference_group_valid", "subject_below_norm"), ("peer_norm_signal",), (), ("resistance_signal",), ...),
    "gain_frame":                FitSpec((), ("positive_outcome_salience",), (), ("fatigue_signal",), ..., extra_block_rules=("target_behavior_type_in:prevention,adoption",)),
    "loss_frame":                FitSpec(("truthful_loss",), ("deadline_pressure", "loss_salience"), (), ("fatigue_signal",), ...),
    "commitment":                FitSpec((), ("activation_gap",), ("intention_signal",), ("friction_signal",), ...),
    "reciprocity":               FitSpec(("unconditional_benefit_given",), ("unconditional_benefit_given",), ("trust_gap_signal",), ("resistance_signal",), ...),
    "timely_reminder":           FitSpec(("trigger_event_available",), ("deadline_pressure",), (), ("fatigue_signal", "recent_exposure_norm"), ...),
    "goal_setting":              FitSpec(("goal_feasibility_known",), ("activation_gap",), (), ("fatigue_signal",), ...),
    "progress_feedback":         FitSpec((), ("progress_made",), (), ("resistance_signal",), ..., extra_block_rules=("activation_gap_max:0.85",)),
    "just_in_time_intervention": FitSpec(("trigger_event_available",), ("deadline_pressure",), (), ("fatigue_signal",), ...),
    "transparency_explanation":  FitSpec((), ("trust_gap_signal",), ("uncertainty_signal",), (), ...),
    "progress_oriented_default": FitSpec(("default_available",), ("progress_made",), (), (), ..., extra_block_rules=("activation_gap_max:0.85",)),
}
```

Regeln: `target_behavior_type_in:<a,b>` liest `context["target_behavior_type"]`
(Kampagnen-Config, in den Personenkontext kopiert); fehlt → blocked
`missing_signal:target_behavior_type`; vorhanden, aber nicht in der Liste →
blocked `target_behavior_type_not_allowed`. `activation_gap_max:0.85` → blocked
`no_progress_to_report`, wenn `activation_gap > 0.85`.

Wertskalierung `[STRUKTUR]`: Jeder Enabler- und Dampener-Wert läuft vor dem
Mittelwert durch `behavioral_heuristics._scale()` (bool → 1.0/0.0, Werte > 1
werden durch 10 geteilt und auf 1 gekappt, sonst Clip auf [0, 1]). Die
Funktion wird dafür nach `behavioral_methods.py` verschoben und aus
`behavioral_heuristics.py` importiert (eine Definition, zwei Verwender).

Tie-Break `[STRUKTUR]`: Bei exakt gleichem `reward` entscheidet die
Reihenfolge in `POLICY_ACTION_SET` (Registry-Reihenfolge). Das ist heute
bereits das Verhalten der stabilen Sortierung in `rank_actions_for_person()`,
wird aber explizit gemacht (Sortierschlüssel um den Registry-Index ergänzen)
und getestet (`tests/test_reward.py::test_equal_reward_tie_breaks_by_registry_order`).
Unter v2 betrifft das vor allem `cognitive_ease` vs. `simplification` bei
reinem Friktionssignal. Bestehende Sonderregeln
in `evaluate_behavioral_method()` (Fatigue ≥ 0.55 für `loss_frame`,
`timely_reminder`, `just_in_time_intervention`; `weak_peer_norm_signal < 0.2`;
`weak_commitment_gap < 0.2`) bleiben unverändert.

`FIT_SCORE_COEFFICIENTS` und `FIT_SCORE_NONLINEAR_METHODS` werden entfernt;
`behavioral_fit_score()` behält Signatur und Rückgabetyp. Der Regressionstest
`test_fit_score_coefficients_reproduce_legacy_formulas` wird ersetzt durch
`test_fit_spec_v2_pinned_values` (Anhang C enthält die Pin-Werte, die das
Implementierungsmodell gegen seine Implementierung prüfen muss).

### 2.7 `ab_mean_difference_ci`: Entscheidung

- Welch-SE bleibt. Quantil aus **Student-t mit Welch–Satterthwaite-Freiheitsgraden** (Welch 1947, Biometrika 34, 28–35; Satterthwaite 1946, Biometrics Bulletin 2(6), 110–114).
- Keine neue Abhängigkeit: Referenzimplementierung in Anhang A ist stdlib-only und gegen Tabellenwerte verifiziert (Abweichung < 0.002 bei df ∈ {1, 2, 5, 10, 18, 30, 100}).
- `ci_method = "welch_t"`. Zusätzliche Felder in `EffectInterval`: `degrees_of_freedom: float`, `small_sample_warning: bool` (`True` wenn `min(n_treatment, n_control) < 30` `[EXPERT_PRIOR]`, Grenze aus `offline_learning.MIN_SAMPLE_SIZE_PER_ARM = 20` bewusst konservativer gewählt).
- Mindestgröße: `n ≥ 2` je Arm, sonst `ValueError` (Varianz undefiniert).
- Bootstrap unverändert (0.90 explorativ).
- Für binäre Outcomes (0/1) ist Welch-t auf Indikatoren eine akzeptable Näherung ab n ≥ 30 je Arm; darunter greift die Warnung. Keine Wilson/Newcombe-Implementierung in dieser Version.

### 2.8 Was ausdrücklich *nicht* geändert wird

Halbwertszeiten (14/90 Tage), Evidenzschwellen (3/14/2/5/6/30), Pattern-Gewichte
(0.25/0.20/0.20/0.15/0.20, Penalty 0.35), Data-Readiness-Split (0.75/0.25): alles
`[EXPERT_PRIOR]`, korrekt ausgewiesen, nicht im Pfad der Recommender-Integration.
Keine Studie gibt diese Zahlen her; ich erfinde keine Alternativen.

---

## 3. Zielarchitektur

### 3.1 Schichten und Verantwortung

```text
                 ┌──────────────────────────────────────────────────────────────┐
  Rohdaten ─────▶│ 0  Security / PII-Vault / Consent      (bestehend, unverändert)│
                 └───────────────┬──────────────────────────────────────────────┘
                                 │ Rohereignisse pro subject_id (input_adapters.adapt_rows)
                 ┌───────────────▼──────────────────────────────────────────────┐
                 │ 0b Signal-Builder (3.5): Ereignis-Historie -> Signalvektor    │
                 │    deterministisch, versioniert, [EXPERT_PRIOR]-Ableitungen   │
                 └───────────────┬──────────────────────────────────────────────┘
                                 │ analytics_rows (subject_id + Signale + CRM-Flags)
                 ┌───────────────▼──────────────────────────────────────────────┐
                 │ 1  Recommender-Layer  "WER ist für WELCHEN Partner relevant?"  │
                 │    Gorse (extern, Go)  ◀── GorseSync (users / merchants /      │
                 │    purchase-feedback)                                          │
                 │    GorseCandidateProvider: Top-K Merchants -> aktive Offers    │
                 │    aus dem Katalog ──▶ row["offer_candidates"]                 │
                 └───────────────┬──────────────────────────────────────────────┘
                                 │ pro subject: [offer_id, merchant_id, rank, score|null, source]
                 ┌───────────────▼──────────────────────────────────────────────┐
                 │ 2  Framing-Layer  "WIE wird es angesprochen, oder gar nicht?" │
                 │    OfferCatalog ──▶ allowed_methods(offer), offer_signals     │
                 │    decide_for_subject(row, catalog, config)                    │
                 │      ∀ offer ∈ Top-K: rank_actions_for_person(ctx, actions=…)  │
                 │      Auswahl (offer, method) mit Margin gegen no_action        │
                 │    deterministisch, kein LLM pro Person                        │
                 └───────────────┬──────────────────────────────────────────────┘
                                 │ SubjectDecision (JSONL), DecisionLogRow
                 ┌───────────────▼──────────────────────────────────────────────┐
                 │ 3  Content & Review   pro (offer, method, segment), nicht pro │
                 │    Person: 3 Varianten (Content-Agent, LLM), Critic,          │
                 │    Governance, Reviewer, Human Approval  (bestehend)           │
                 └───────────────┬──────────────────────────────────────────────┘
                                 │
                 ┌───────────────▼──────────────────────────────────────────────┐
                 │ 4  Outreach-Export (Re-Identifikation nur hier, bestehend)     │
                 │    Outcome-Store ◀── Redemptions/Clicks ──▶ GorseSync feedback │
                 └──────────────────────────────────────────────────────────────┘
```

**Entscheidungseinheit `[STRUKTUR]`:** `(subject_id, offer_id, method)`.
`PRODUCT_VISION_V2.md` ("one pseudonymous individual and one confirmed target
behavior") bleibt gültig; das Angebot ist die Konkretisierung des
Zielverhaltens ("Angebot X einlösen").

### 3.2 Namensentscheidung ("Framing Engine")

- Produkt-/Repo-Name bleibt **Nudge Engine**. Code-Module werden nicht umbenannt.
- Innerhalb der Recommender-Architektur heißt Schicht 2 **"Framing-Layer"**.
  Das ist für Außendarstellung korrekt, untertreibt aber intern: die Schicht
  entscheidet auch *ob* (Eligibility, `no_action`) und *welcher Mechanismus*.
- `PRODUCT_VISION_V2.md` bekommt in Phase 4 einen Glossar-Absatz
  ("Recommender-Layer = Targeting, Framing-Layer = Eligibility + Mechanismus +
  Framing"), sonst keine Terminologieänderung.

### 3.3 Angebotskatalog (`OfferCatalog`)

Deterministisch, vom Operator gepflegt, JSON-Datei `config/offer_catalog.json`
(Pfad per Config). Schema:

```json
{
  "catalog_version": "2026-10-10T00:00:00Z",
  "offers": [
    {
      "offer_id": "popcorn_3eur",
      "merchant_id": "kino_mitte_01",
      "partner_id": "partner_cinemagroup",
      "source": "partner",
      "title_internal": "3 EUR Popcorn-Gutschein",
      "categories": ["kino", "freizeit", "snack"],
      "gorse_labels": {"domain": "kino", "value_band": "low"},
      "allowed_methods": ["gain_frame", "timely_reminder", "progress_feedback", "default"],
      "offer_signals": {
        "deadline_pressure": 0.6,
        "positive_outcome_salience": 0.8,
        "truthful_loss": false,
        "unconditional_benefit_given": true,
        "default_available": false,
        "trigger_event_available": true
      },
      "contraindications": {"vulnerability_flag": true},
      "valid_from": "2026-10-01",
      "valid_until": "2026-12-31",
      "redemption_mode": "wallet_auto",
      "requires_human_review": false
    }
  ]
}
```

Regeln:
- `allowed_methods` ⊆ `action_methods()` ohne `no_action`; `no_action` wird immer ergänzt. Unbekannte Methode → Katalog-Validierung schlägt fehl (`OfferCatalogError`).
- `offer_signals` dürfen nur Schlüssel aus Abschnitt 2.5 (Katalog-Spalte) enthalten; sie **überschreiben** gleichnamige Personensignale im Kontext (`ctx = {**row, **offer_signals}`).
- `contraindications`: Dict Feld→Wert; trifft es auf die Person zu → Offer für diese Person `blocked:contraindicated`.
- Ungültiges Datum (`valid_until` < Laufdatum) → Offer `blocked:expired`.
- Der Katalog ist der **einzige** Ort, an dem Gorse-Items (Merchants, 4.1) und Methoden (Engine) verbunden werden. Gorse kennt keine Methoden und keine Angebote; die Engine kennt keine Gorse-Scores als Fit.
- `merchant_id` ist Pflicht und muss im Merchant-Register (`config/merchants.json`, Schema: `merchant_id`, `partner_id`, `categories`, `location_id`, `active`) existieren. Ein Merchant kann 0..n aktive Offers haben.
- `redemption_mode ∈ {"wallet_auto", "partner_code"}` (ENTSCHIEDEN, Runde 2 Nr. 5, beide unterstützt). `wallet_auto`: Einlösung entsteht als `offer_redeemed`-Ereignis aus dem Transaktionsstrom (Kauf beim `merchant_id` innerhalb des Attributionsfensters 4.6 mit gesetzter Angebots-Referenz); keine Partnerliste nötig. `partner_code`: Einmalcode nach 4.7 Nr. 3, Einlösung kommt vom Partner als `(voucher_code, redeemed_at)`.
- Keine Kontingente oder Budgets (ENTSCHIEDEN, Nr. 4): die Auswahl bleibt strikt pro Person unabhängig (R1), es gibt keinen Allokationsschritt. Keine Partner-Exklusivität (Nr. 6): konkurrierende Partner derselben Kategorie konkurrieren über den Reward. Genau ein Angebot pro Person und Lauf (Nr. 3), bereits so in 4.3 Schritt 4.
- `source ∈ {"internal", "partner"}`. Partner-Offers haben `requires_human_review` zwingend `true` (Validierung schlägt sonst fehl) und dürfen keine Methode aus `HUMAN_REVIEW_METHODS` in `allowed_methods` führen, bis ein Governance-Eintrag `partner_method_review[partner_id]` in der Kampagnen-Config die Methode freigibt.
- **Nachträgliche Befüllung (BEWUSST OFFEN, Q2):** Der Katalog wird in Phase 4/5 mit `config/offer_catalog.example.json` (Kino-Beispiel plus zwei Restaurant-Beispiele) betrieben. Der Katalog wird bei jedem Batch-Lauf neu geladen und mit `catalog_version` in jede Entscheidung gestempelt; ein leerer `offers`-Array ist gültig und führt zu `offer_candidates = []` für alle (→ `no_action`, `no_offer_candidates`). Damit ist das Befüllen mit echten Partner-Angeboten ein reiner Datenvorgang ohne Codeänderung. Gorse-Training hängt nicht vom Katalog ab (Items sind Merchants).

### 3.4 Modell-Governance zur Laufzeit (Korrektur des Konzeptpapiers)

| Pipeline-Schritt | Konzeptpapier | **Entscheidung** | Begründung |
|---|---|---|---|
| Gorse-Ansteuerung, Sync, Kandidatenabruf | Haiku | **kein Modell** (deterministischer REST-Client) | Es gibt nichts zu "klassifizieren"; Labels kommen aus dem Katalog. |
| Katalog-Anreicherung (Kategorien/Labels aus Freitext-Angebotsbeschreibungen) | – | Haiku, einmalig pro Katalogversion, Ergebnis wird vom Operator freigegeben | Einzige repetitive LLM-Aufgabe mit niedriger Komplexität. |
| Framing-Layer pro Person (Eligibility, Fit, Risk, Auswahl) | Sonnet | **kein Modell** (deterministisch, wie heute) | Bei 100k Personen ist ein LLM-Call pro Zeile weder nötig noch governbar. Tokenkosten pro Person: 0. |
| Content-Varianten pro `(offer, method, segment)` | – | Sonnet | Wenige hundert Generierungen pro Kampagne, nicht 100k. |
| Critic / Governance / Reviewer | – | Sonnet (bestehende Agent-Rollen) | pro Kampagne, nicht pro Person. |
| Kalibrierungsvorschläge (Offline Learning) | – | deterministisch + Fable-Review vor Publish | Spec §12 verlangt drei Gates inkl. Mensch. |
| Finale Abnahme vor Livegang | Fable | Fable | unverändert. |

Konsequenz für die Kostenfrage des Konzeptpapiers: Laufzeitkosten skalieren
mit Anzahl `(offer, method, segment)`-Kombinationen, nicht mit Kundenzahl.

### 3.5 Signal-Builder: Ereignis-Historie → Signalvektor (neu in 1.1, Q1)

**Ausgangslage (ENTSCHIEDEN, Q1):** Pro Kunde liegt eine echte Transaktionshistorie
vor: Location/Ort, Zeitpunkt, Häufigkeit, Ausgabehöhe, Kontoeinzahlungen,
Zeitspanne Einzahlung→Ausgabe, Präferenzdaten. Mehrere Zeilen pro Kunde. Der
Framing-Layer braucht einen Signalvektor pro Kunde. Diese Verdichtung existiert
im Code nicht und wird hier vollständig festgelegt.

**Einordnung:** Der Signal-Builder ist eine *deterministische Feature-Ableitung*,
keine Verhaltensdiagnose. Jede Ableitung ist `[EXPERT_PRIOR]`, versioniert
(`SIGNAL_BUILDER_VERSION = "signal_builder_v1_expert_prior_not_validated"`) und
im Output pro Signal mit `derivation` und `evidence_count` nachvollziehbar.
**Johannes prüft jede Ableitung in Phase 3b auf fachliche Plausibilität**
(Gate G1 im Bauplan), bevor sie gegen echte Daten läuft.

**Eingang:** Ausgabe von `input_adapters.adapt_rows()` (bestehend, getestet,
weist Identitätsfelder ab). Ereignistypen (`event_type`), die der Builder
kennt; alles andere wird ignoriert und gezählt (`ignored_event_types`):

| `event_type` | Pflichtfelder in `value` | Bedeutung |
|---|---|---|
| `purchase` | `merchant_id`, `category`, `amount`, optional `location_id` | Kauf/Besuch bei Merchant |
| `deposit` | `amount` | Kontoeinzahlung |
| `offer_received` | `offer_id`, `merchant_id` | Angebot zugestellt (Exposure) |
| `offer_clicked` | `offer_id` | Angebot geöffnet |
| `offer_redeemed` | `offer_id`, `merchant_id`, optional `amount` | Angebot eingelöst |
| `nudge_sent` | `method`, optional `offer_id` | Ansprache ausgespielt (aus `outreach_export`) |
| `preference_stated` | `categories: list[str]` | Erklärte Präferenz (CRM) |

Modul `src/signal_builder.py`:

```python
@dataclass(frozen=True)
class SignalBuilderConfig:
    as_of: str                              # ISO-8601 UTC, Entscheidungszeitpunkt
    target_category: str                    # Kampagne: Kategorie des Zielangebots
    target_merchant_id: str | None          # Kampagne: Merchant, falls fest; sonst pro Offer in decide_for_subject
    recent_window_days: int = 90            # [EXPERT_PRIOR]; Platzhalter bis Historientiefe bekannt (Runde 2 Nr. 8)
    exposure_window: str = "calendar_month" # wird aus governance_policy.contact_cap.period gesetzt (4.10); ENTSCHIEDEN Runde 2 Nr. 17 = calendar_month
    half_life_days: float = 30.0            # [EXPERT_PRIOR]; Platzhalter, nicht an reale Verteilung anpassen (Nr. 8)
    frequency_target: int = 3               # [EXPERT_PRIOR], identisch mit PatternScoringConfig.frequency_target
    trust_recency_days: int = 180           # [EXPERT_PRIOR]
    peer_group_min_size: int = 50           # [EXPERT_PRIOR]
    frequency_cap: int = 3                  # wird aus governance_policy.contact_cap.count gesetzt (4.10); 3 = Default

def build_signal_vector(observations: list[dict], *, config: SignalBuilderConfig,
                        peer_stats: PeerStats | None) -> SignalVector: ...
def build_peer_stats(all_subject_vectors: Iterable[dict], *, config) -> PeerStats: ...   # zweiter Pass
```

Ableitungstabelle v1 (alle Zähler sind **zeitlich gewichtet** mit
`temporal_decay(age_days, half_life_days)` und auf `recent_window_days`
beschränkt, sofern nicht anders angegeben; `clip01` überall):

| Engine-Signal | Ableitung | Status |
|---|---|---|
| `activation_gap` | `1 − min(1, decayed_purchase_count(target_category) / frequency_target)` | `[EXPERT_PRIOR]`; Bedeutung: "Abstand zu regelmäßiger Aktivität in der Zielkategorie" |
| `progress_made` | `1 − activation_gap` (2.5) | abgeleitet |
| `baseline_activation_score` (= `expected_natural_progress` für `estimate_no_action_utility`) | **Korrigiert in 1.3 (Befund S2):** nicht mehr `= progress_made`. Das Zielverhalten ist "Angebot einlösen", nicht "in der Kategorie aktiv sein"; mit `= progress_made` hätte ein Stammkunde (progress 1.0) eine unschlagbare `no_action`-Utility, und Retention-Kampagnen wären strukturell unmöglich. Neu, in dieser Reihenfolge: (1) zeitgewichtete Einlösequote der Person über `offer_received` → `offer_redeemed` im `recent_window`, wenn ≥ 3 Exposures vorliegen; sonst (2) `config.no_action_baseline.mean_outcome`, wenn gemessen; sonst (3) `governance_policy.natural_progress_prior` (Default 0.42, **aus dem heutigen Code übernommen, nicht hergeleitet**, `[EXPERT_PRIOR]`, in Anhang B enthalten). `signal_derivations` dokumentiert, welche Stufe griff (`natural_progress_source ∈ {own_redemption_rate, campaign_baseline, policy_prior}`). | `[STRUKTUR]` + `[EXPERT_PRIOR]` |
| `own_merchants` | Liste der Top-`K_m` `merchant_id` der Person nach zeitgewichteter Kaufzahl in `target_category` (für `targeting_mode = retention/mixed`, 4.1) | deterministisch |
| `recent_nudge_count` | Anzahl `nudge_sent` ∪ `offer_received` **im Kalendermonat von `as_of`** (ungewichtet; Monatsgrenze in der Zeitzone der Governance-Policy, Default `Europe/Berlin`) | deterministisch; bei wöchentlicher Kadenz (Nr. 17) ist damit spätestens der vierte Lauf eines Monats für bereits dreimal kontaktierte Personen `no_action` (`frequency_cap_exceeded`) |
| `recent_exposure_norm` | `min(1, recent_nudge_count / frequency_cap)` | abgeleitet |
| `fatigue_signal` | `mean(recent_exposure_norm, ignored_ratio)`; `ignored_ratio = offer_received ohne offer_clicked/offer_redeemed innerhalb 14 Tagen / offer_received` im `recent_window`; keine Exposures → `fatigue_signal = 0.0` | `[EXPERT_PRIOR]` gleiche Gewichte; 14 Tage `[EXPERT_PRIOR]` |
| `trust_gap_signal` (pro Merchant) | `0.0` wenn `purchase` bei `target_merchant_id` in `trust_recency_days`; `0.5` wenn älter; `1.0` wenn nie | `[EXPERT_PRIOR]`, ordinal |
| `friction_signal` | `offer_clicked ohne offer_redeemed / offer_clicked` im `recent_window`; keine Klicks → **absent** | `[EXPERT_PRIOR]`; Proxy "angefangen, nicht abgeschlossen" |
| `resistance_signal` | **Korrigiert, 2026-10-26 (Befund Johannes, 4.19):** nicht mehr pauschal `absent`. `= ignored_ratio` (dieselbe Größe wie in `fatigue_signal`: wiederholtes Nicht-Reagieren auf zugestellte Angebote trotz Exposure); keine Exposures → **absent**, nie stillschweigend 0. Reaktanz-Proxy (Brehm 1966), **kein** aus Verhalten abgeleitetes Persönlichkeitsmerkmal — bleibt im nach `docs/CUSTOMER_MODEL_RESEARCH_GATE.md` erlaubten Bereich ("beobachtetes Muster", nicht "zugewiesene Eigenschaft"). Korreliert aktuell mit `fatigue_signal`, bis eine unabhängige Quelle (geplant: Ticket-Textanalyse, `docs/TICKET_SIGNAL_RESEARCH_GATE.md`) beide trennt. | `[EXPERT_PRIOR]`; dieselbe Evidenzbasis wie `fatigue_signal`, offengelegt |
| `intention_signal` | `1.0` wenn `target_category` in erklärten Präferenzen, sonst absent | deterministisch |
| `peer_norm_signal` | Anteil der Referenzgruppe mit `purchase` bei `target_merchant_id` (oder in `target_category`, wenn kein Merchant) im `recent_window` | `[STRUKTUR]` |
| `peer_reference_group_valid` | Referenzgruppe = alle Subjekte mit gleicher Top-Kategorie (höchster decayed Kaufanteil); `True` wenn Größe ≥ `peer_group_min_size` | `[EXPERT_PRIOR]` 50 |
| `subject_below_norm` | `decayed_purchase_count(target_category)` < Median der Referenzgruppe | deterministisch |
| `deposit_to_spend_latency_norm` | `min(1, median(Tage Einzahlung → erste Ausgabe danach) / 30)`; wird **nur gespeichert, nicht als Engine-Signal verwendet** (Richtung für Present-Bias-Heuristik fachlich unklar; Johannes entscheidet in G1) | BEWUSST OFFEN |
| `switching_cost_signal`, `loss_salience`, `option_count`, `attention_signal`, `uncertainty_signal`, `deadline_pressure` (Personenebene) | **nicht ableitbar aus Transaktionsdaten → absent** | Konsequenz: Methoden, die nur davon abhängen, sind für Transaktionsdaten blockiert (`default` nur über `friction_signal`, `cognitive_ease`/`simplification` nur über `friction_signal`). `deadline_pressure` kommt ausschließlich aus dem Katalog. `resistance_signal` nicht mehr hier — siehe eigene Zeile oben (4.19). |
| `consent`, `consent_recommender_profiling`, `vulnerability_flag` | **nie abgeleitet**, nur CRM-Feld | fehlt → bestehende Gates (hold / no_action) |
| `journey_stage` | nicht gesetzt (→ `_journey_fit` neutral 0.5) | `[STRUKTUR]` v1 |

Ausgabe `SignalVector.as_row()` = flaches Dict mit `subject_id`, allen
vorhandenen Signalen, `signal_builder_version`, `signal_derivations:
{signal: {"derivation": str, "evidence_count": int, "window_days": int}}`,
`ignored_event_types: dict[str, int]`. Nicht ableitbare Signale fehlen im
Dict (kein `None`, kein `0.0`), damit die bestehende "missing_signal"-Semantik
greift.

Zwei-Pass-Ablauf im Batch: Pass 1 `build_signal_vector` für alle Subjekte ohne
`peer_stats` (Kategorie-Anteile), `build_peer_stats` über alle, Pass 2 ergänzt
die Peer-Signale. Bei 100k Subjekten bleibt Pass 1 chunkweise; `PeerStats`
hält nur Gruppengrößen und Mediane (O(#Kategorien)).

**Neuer Daten-Vertrag:** `data_contracts.py::evaluate_transaction_data_contract(observations)`
analog zu `evaluate_activation_data_contract`: required = {identity (`subject_id`),
timestamp (`observed_at`), event_type, consent}; optional = {merchant_id, category,
amount, preference}. Readiness-Formel unverändert (0.75/0.25).

---

## 4. Schnittstellenverträge

### 4.1 Gorse-Adapter (`src/recommender/`)

Verifiziert gegen `gorse-io/gorse` `server/rest.go` (master, 2026-10-10):

| Zweck | HTTP | Felder |
|---|---|---|
| User anlegen (Bulk) | `POST /api/users` | `[{"UserId": "<subject_id>", "Labels": {…}, "Comment": ""}]` |
| Item anlegen (Bulk) | `POST /api/items` | `[{"ItemId": "<merchant_id>", "IsHidden": false, "Categories": [<merchant categories>], "Labels": {"partner_id": "...", "location_id": "..."}, "Timestamp": "<ISO>", "Comment": ""}]` |
| Item ausblenden | `PATCH /api/item/{item-id}` | `{"IsHidden": true}` (Merchant inaktiv) |
| Feedback (Bulk) | `POST /api/feedback` (insert) / `PUT /api/feedback` (upsert) | `[{"FeedbackType": "...", "UserId": "<subject_id>", "ItemId": "<merchant_id>", "Value": 1.0, "Timestamp": "<ISO>", "Comment": ""}]` |
| Empfehlungen | `GET /api/recommend/{user-id}?n=<K_m>` mit Header `X-API-Version: 2` | Antwort `[{"Id": "<merchant_id>", "Score": <float>}]`; ohne Header nur `["<merchant_id>", …]`. Adapter akzeptiert **beide** Formen. `category=<target_category>` wird gesetzt, wenn die Kampagne eine Zielkategorie hat. **Niemals** `write-back-type` setzen (sonst schreibt Gorse Pseudo-Feedback). |

**Item-Universum (ENTSCHIEDEN in 1.1, aus Q2+Q5):** Gorse-Items sind
**Merchants** (Partner/Locations aus `config/merchants.json`), nicht Angebote.
Begründung: Die echte Historie (Q5) besteht aus Besuchen/Käufen bei Locations;
Angebote existieren noch nicht (Q2). Gorse lernt "welcher Kunde ist für welchen
Merchant relevant"; der Katalog mappt Merchant → aktive Offers. Damit trainiert
Gorse ab Tag 1 personalisiert, und Angebote lassen sich später ohne
Neutraining anhängen.

Feedback-Typen `[STRUKTUR]`: `purchase` (positiv, Value 1.0, aus Transaktionshistorie;
Zeitstempel = Kaufzeitpunkt), `redeemed` (positiv, Value 1.0), `clicked` (positiv,
Value 0.5), `impression` (read). `amount` wird **nicht** als Value übergeben
(Ausgabehöhe ist kein Relevanzmaß und könnte Einkommens-Rückschlüsse erlauben).
Gorse-Config: `positive_feedback_types = ["purchase", "redeemed", "clicked"]`,
`read_feedback_types = ["impression"]`.

Kandidaten-Expansion im `GorseCandidateProvider`: `recommend(subject_id, n=K_m)`
mit `K_m = config.recommender.max_merchants_per_subject` (Default 5 `[ENGINEERING]`)
→ für jeden Merchant in Rang-Reihenfolge `catalog.active_offers_for_merchant()`
→ `offer_candidates` in Reihenfolge (Merchant-Rang, Katalog-Reihenfolge), gekappt
auf `max_offers_per_subject`. Jede `OfferCandidate` trägt zusätzlich
`merchant_id` und `merchant_rank`. Merchants ohne aktive Offers erzeugen keine
Kandidatin, werden aber in `AttachReport.merchants_without_offers` gezählt.

**Targeting-Modus (neu in 1.3, Befund S1 der Gesamtprüfung):** Gorse
empfiehlt standardmäßig **nur Items ohne bestehendes Feedback** des Nutzers
(Konfigurationsschlüssel `recommend.replacement.enable_replacement`, Default
`false`). Mit `purchase` als Positiv-Feedback liefert `recommend()` daher
ausschließlich Merchants, die die Person **noch nie besucht hat**. Das ist
Discovery. Das Kino-Beispiel des Konzeptpapiers ("Vielgänger bekommt
Popcorn-Gutschein") ist Retention und wäre so unerreichbar. Deshalb trägt jede
Kampagne `targeting_mode`:

| `targeting_mode` | Kandidatenquelle | Gorse-Aufruf |
|---|---|---|
| `retention` | Signal-Builder: die Top-`K_m` Merchants der Person nach zeitgewichteter Kaufzahl in `target_category` (`row["own_merchants"]`) | keiner |
| `discovery` | `recommend()` wie oben | ja |
| `mixed` | erst `retention`-Liste, dann `discovery`-Liste, Duplikate entfernt, gekappt auf `K_m` | ja |

`enable_replacement` bleibt `false` und wird in `deploy/gorse/config.toml`
explizit gesetzt und kommentiert. `OfferCandidate.source` erhält den
zusätzlichen Wert `"own_history"`. AC32 prüft, dass im Modus `retention` kein
Gorse-Aufruf stattfindet und im Modus `discovery` kein bereits besuchter
Merchant als Kandidat erscheint.

**Sensible Kategorien (neu in 1.3, Befund S6):** Merchants, deren `categories`
eine Kategorie aus `governance_policy.sensitive_categories` enthalten, werden
**nicht** nach Gorse synchronisiert (weder als Item noch als Feedback) und
können nicht `target_category` einer Kampagne sein (`campaign_config_invalid:sensitive_category`).
Begründung: Kaufverhalten in solchen Kategorien (z. B. Apotheke, religiöse
Einrichtungen, Glücksspiel) lässt Rückschlüsse auf besondere Kategorien
personenbezogener Daten zu; sie dürfen weder Trainingssignal noch Zielgruppe
sein.

| Weitere Endpunkte | HTTP | Verhalten |
|---|---|---|
| Hat User Feedback? | `GET /api/user/{user-id}/feedback` | leer → `source = "fallback"`, sonst `"personalized"` |
| Health | `GET /api/health/ready` | vor jedem Batch; nicht 200 → Batch `hold` |
| User löschen | `DELETE /api/user/{user-id}` plus `DELETE /api/feedback/{user-id}/{item-id}` je Feedback | Löschkonzept 4.14 |
| Auth | Header `X-API-Key: <key>` | aus Umgebungsvariable `GORSE_API_KEY`; nie aus Config-Datei, nie geloggt |

Modell-Frische: `sync()` muss im selben Lauf **vor** `attach()` abgeschlossen
sein; `AttachReport.sync_completed_at` wird gestempelt. Gorse trainiert
asynchron, daher gilt für Discovery: Empfehlungen können bis zum nächsten
Gorse-Trainingszyklus auf dem Stand des Vorlaufs sein; das ist akzeptiert und im
Betriebshandbuch erklärt.

Module und Signaturen:

```python
# src/recommender/gorse_client.py
class GorseClient:
    def __init__(self, base_url: str, api_key: str, *, timeout_s: float = 10.0, retries: int = 3) -> None: ...
    def ready(self) -> bool: ...
    def upsert_users(self, users: list[dict]) -> int: ...
    def upsert_items(self, items: list[dict]) -> int: ...
    def hide_item(self, item_id: str) -> None: ...
    def upsert_feedback(self, feedback: list[dict]) -> int: ...
    def recommend(self, user_id: str, *, n: int, categories: list[str] | None = None) -> list[tuple[str, float | None]]: ...
    def user_has_feedback(self, user_id: str) -> bool: ...
# Nur urllib.request; Retries mit exponentiellem Backoff 0.5s/1s/2s [ENGINEERING]; jede Antwort != 2xx -> GorseError.

# src/recommender/gorse_sync.py
def build_gorse_users(analytics_rows: list[dict], *, label_allowlist: tuple[str, ...]) -> list[dict]: ...
def build_gorse_items(catalog: OfferCatalog) -> list[dict]: ...
def build_gorse_feedback(events: list[dict]) -> list[dict]: ...
def sync(client: GorseClient, *, users, items, feedback) -> SyncReport: ...

# src/recommender/candidate_provider.py
class CandidateProvider(Protocol):
    def attach(self, analytics_rows: list[dict], *, k: int, categories: list[str] | None) -> AttachReport: ...
class GorseCandidateProvider(CandidateProvider): ...        # ruft recommend() pro subject_id
class RecordedCandidateProvider(CandidateProvider): ...     # liest tests/fixtures/gorse_candidates_*.json
class NullCandidateProvider(CandidateProvider): ...         # setzt offer_candidates = [] für alle
```

### 4.2 PII-Grenze (verbindlich)

1. Gorse sieht **ausschließlich** `subject_id` (HMAC-Pseudonym aus `pii_vault.stable_subject_id`), `offer_id`, Feedback-Typ, Zeitstempel, und User-Labels aus einer **Allowlist** (`config.recommender.user_label_allowlist`, Default leer). Freitext-Felder (`Comment`) sind immer `""`.
2. `build_gorse_users()` wirft `ValueError`, wenn ein Label-Schlüssel nicht in der Allowlist ist oder ein Wert einen E-Mail-/Telefon-Pattern aus `pii_vault.py` enthält. Jeder Payload wird zusätzlich durch `pii_vault.analytics_rows_are_pii_safe()` geprüft.
3. Verbotene Labels (hart codiert, `FORBIDDEN_LABEL_KEYS`): alles aus `PII_FIELD_NAMES`, `IDENTITY_FIELD_NAMES`, sowie `vulnerability_flag`, `consent`, `health*`, `religion`, `ethnicity`, `age`, `gender`, `income`.
4. `subject_id`-Stabilität: Alle Gorse-Schreibvorgänge verwenden dieselbe `vault_secret` und `key_version` (`config.recommender.subject_key_version`, Default `"v1"`). Eine Schlüsselrotation erfordert vollständigen Re-Sync; der Adapter verweigert Sync, wenn `key_version` nicht mit dem in `vault/recommender_sync_state.json` gespeicherten Wert übereinstimmt.
5. Es werden nur Zeilen mit `consent is True` synchronisiert. Das zusätzliche Profiling-Gate `consent_recommender_profiling is True` ist **angelegt, aber per Governance-Policy deaktiviert** (`profiling_gate_enabled: false`, ENTSCHIEDEN Runde 2 Nr. 14), weil die Double-Opt-in-Filterung vorgelagert stattfindet, bevor Daten ins System gelangen. Ist das Gate aktiviert, gilt: fehlt das Feld oder ist es nicht `True`, wird kein User gesynct und der Batch meldet `profiling_consent_missing` pro Zeile. Die juristische Bestätigung, dass der vorgelagerte Double-Opt-in die Rechtsgrundlage für Profiling abdeckt, bleibt **Gate G3 vor Livegang** (Ausspielung an Kunden); Sync echter, vorgefilterter Daten nach Gorse im Piloten auf Auftraggeber-Infrastruktur (Nr. 15) ist davon nicht blockiert.
6. Gorse läuft im selben Netzwerk-Trust-Boundary wie die Engine; `base_url` muss `https://` sein oder `localhost`/`127.0.0.1`.
7. `purchase`-Feedback enthält nur `subject_id`, `merchant_id`, Zeitstempel. Keine Beträge, keine Locations auf Nutzerseite (Location ist Merchant-Attribut).

### 4.3 Per-Subject-Kandidatenvertrag (ersetzt das globale `config["actions"]`)

**Feld auf der Analytics-Row:** `offer_candidates: list[OfferCandidate]`, gesetzt von `CandidateProvider.attach()`.

```python
OfferCandidate = {
    "offer_id": str,
    "merchant_id": str,
    "merchant_rank": int,     # 1-basiert, Gorse-Reihenfolge des Merchants
    "rank": int,              # 1-basiert, Reihenfolge nach Expansion (4.1)
    "score": float | None,    # Gorse-Score des Merchants falls API v2, sonst None; NIE in action_fit verwenden
    "source": "personalized" | "fallback" | "recorded",
    "provider": "gorse" | "recorded" | "null",
    "fetched_at": str         # ISO-8601 UTC
}
```

**Neue Funktion** `src/reward.py::decide_for_subject(row, *, catalog, config) -> SubjectDecision`:

```text
1. Ist "offer_candidates" nicht im row-Dict  -> Legacy-Pfad:
       policy_decision_for_person(row, actions=config.get("actions"))
       und candidate_mode = "legacy_global".            (Rückwärtskompatibel, bestehende Tests unverändert)
2. offer_candidates == []                      -> SubjectDecision(selected_offer_id=None,
       selected_action="no_action", reason_codes=["no_offer_candidates"], candidate_mode="per_subject_offers")
       KEIN Fallback auf den Gesamtkatalog. KEIN hold.
3. Sonst für jede Kandidatin bis K = config.recommender.max_offers_per_subject (Default 3 [ENGINEERING]):
       offer = catalog.get(offer_id)   (unbekannt -> offer_result.status = "blocked:unknown_offer")
       contraindiziert / abgelaufen     -> "blocked:contraindicated" / "blocked:expired"
       ctx = {**row, **offer.offer_signals, "target_behavior_type": config.target_behavior_type,
              "recent_exposure_norm": ..., "progress_made": ...}
       # deadline_pressure (neu in 1.3, Befund S7): fehlt der Katalogwert, wird er aus valid_until
       # abgeleitet: clip01(1 - days_until(valid_until, as_of) / 30)  [EXPERT_PRIOR, in Anhang B];
       # ein gesetzter Katalogwert gilt als statische Obergrenze: ctx["deadline_pressure"] =
       # max(catalog_value, derived) nur wenn der Katalog "deadline_pressure_dynamic": true setzt,
       # sonst der Katalogwert. Quelle wird als deadline_pressure_source im offer_result vermerkt.
       # Merchant-spezifische Signale (trust_gap_signal, peer_norm_signal, subject_below_norm) werden
       # vom Signal-Builder pro Merchant unter row["merchant_signals"][merchant_id] geliefert und hier
       # in ctx gemergt: ctx.update(row.get("merchant_signals", {}).get(offer.merchant_id, {}))
       actions = [m for m in offer.allowed_methods if m in config.allowed_methods] + ["no_action"]
       ranking = rank_actions_for_person(ctx, actions=actions)
       offer_result = {offer_id, rank, source, ranking, best = erstes Element mit status in {hypothesis, approve}}
4. Auswahl: über alle offer_results das best mit maximalem reward, das kein no_action ist und
   reward - no_action_utility >= no_action_margin erfüllt. Gleichstand über Offers -> kleinerer
   Gorse-rank; Gleichstand innerhalb eines Offers -> Registry-Reihenfolge (2.6).
   Gibt es keines -> selected_action = "no_action", reason_codes = ["no_action_wins_all_offers"].
5. Output SubjectDecision (JSON-serialisierbar):
   { subject_id, candidate_mode, selected_offer_id, selected_action, selected_status,
     selected_reason_codes, selected_result, offer_results: [...], no_action_utility,
     ranking_mode, claim_type, decision_model_version, fit_score_model_version,
     catalog_version, calibration_status, comparison_type: "decision_to_test_index" }
```

`policy_decision_for_person()` und `rank_actions_for_person()` behalten
Signatur und Verhalten. `_policy_decisions()` in `analysis_service.py` ruft
künftig `decide_for_subject()`; der bestehende Report-Builder liest
`selected_action`/`selected_result` wie bisher (Felder bleiben erhalten).

### 4.4 Verhalten bei Ausfällen (fail-closed)

| Situation | Verhalten | Reason Code |
|---|---|---|
| Gorse `ready()` False | Batch wird nicht gestartet; `BatchResult.status = "hold"`, 0 Entscheidungen | `recommender_unavailable` |
| `recommend()` wirft nach Retries | Zeile bekommt `offer_candidates = []` **und** `candidate_error = "<msg>"`; Batch läuft weiter; Batch-Summary zählt `candidate_fetch_failures`; Batch-Status `"partial"` wenn > 0 | `candidate_fetch_failed` (pro Zeile) |
| > `config.recommender.max_failure_ratio` (Default 0.05 `[ENGINEERING]`) der Zeilen fehlgeschlagen | Batch abgebrochen, bisherige Ausgabe behalten, Status `"aborted"` | `candidate_failure_ratio_exceeded` |
| Katalog ungültig | Batch nicht gestartet | `offer_catalog_invalid` |
| `offer_id` aus Gorse nicht im Katalog | nur diese Kandidatin `blocked:unknown_offer`; Summary zählt | – |

### 4.5 Batch-Runner (`src/batch_runner.py`)

```python
@dataclass(frozen=True)
class BatchConfig:
    chunk_size: int = 500                      # [ENGINEERING]
    max_offers_per_subject: int = 3            # [ENGINEERING]
    output_path: Path                           # JSONL, eine SubjectDecision pro Zeile
    decision_log_path: Path | None              # LocalOutcomeStore (Phase 6)
    report_row_limit: int = 25                  # ersetzt MAX_POLICY_ROWS für Anzeige

def run_policy_batch(analytics_rows: Iterable[dict], *, catalog: OfferCatalog,
                     provider: CandidateProvider, config: dict, batch: BatchConfig) -> BatchResult: ...
```

- Verarbeitung chunkweise; pro Chunk: `provider.attach(chunk)` → `decide_for_subject` pro Zeile → JSONL-Append. Speicher hält maximal einen Chunk plus Zähler.
- `BatchResult`: `status ∈ {"completed","partial","aborted","hold"}`, `rows_total`, `rows_decided`, `selected_by_action: dict`, `selected_by_offer: dict`, `no_action_reasons: dict`, `candidate_fetch_failures`, `duration_s`, `run_id`, `catalog_version`, `decision_model_version`, `governance_policy_version`, `review_pack`.
- `review_pack` (ENTSCHIEDEN, Runde 2 Nr. 19): Freigabeformat pro Kampagne = Zusammenfassung (alle Zähler oben) plus **Stichprobe von 25 Entscheidungen**, geschichtet nach `selected_action` (proportional, mindestens eine je vorkommender Aktion, Rest nach Anteil; deterministisch über `run_id` als Seed). Jede Stichprobenzeile enthält die vollständige `SubjectDecision`. Das Review-Pack wird als `<output_path>.review.json` und als Markdown über `reporting.build_decision_report()` geschrieben; der bestehende `approval.evaluate_approval()`-Aufruf mit `required_scope="pilot_review"` bindet die Freigabe an `run_id`. Rolle/Name des Freigebers: `governance_policy.approver_role` (TEILWEISE OFFEN, Platzhalter `"campaign_owner"`).
- `analysis_service.py`: `MAX_POLICY_ROWS` → `REPORT_ROW_LIMIT = 25`, nur noch in `_segment_rows()` und im Markdown-Report. `_policy_decisions()` verarbeitet **alle** Zeilen; `config["max_policy_rows"]` bleibt als optionales Limit erhalten, und der Report trägt `policy_rows_processed` / `policy_rows_truncated: bool`.
- CLI `scripts/run_batch.py --rows <jsonl|csv> --catalog <json> --provider gorse|recorded|null --config <json> --out <jsonl>`; Exit-Code ≠ 0 bei Status `hold`/`aborted`.
- Determinismus: gleicher Input + gleicher `RecordedCandidateProvider` → byte-identische Ausgabe (Timestamps über `config["run_timestamp"]` injizierbar).

### 4.6 Decision-Log (Phase 6)

Jede `SubjectDecision` erzeugt genau eine `DecisionLogRow` über das bestehende
`outcome_store.build_decision_log_row()`. Erweiterung von
`ALLOWED_CONTEXT_SIGNAL_KEYS` um `progress_made`, `recent_exposure_norm`,
`positive_outcome_salience`, `loss_salience`, `switching_cost_signal`; neues
Feld `offer_id: str | None` in `DecisionLogRow` (Allowlist-Prinzip bleibt).
Outcome-Rückfluss (`redeemed`, `clicked`, `impression`) wird über
`gorse_sync.build_gorse_feedback()` auch nach Gorse gespiegelt. Kalibrierung
bleibt offline und dreifach gegated (unverändert). Outcome-Metrik (ENTSCHIEDEN,
Q10): `redeemed` primär, `clicked` sekundär; `ALLOWED_OUTCOME_KEYS` wird um
`redeemed`, `clicked`, `impression` erweitert, `offline_learning` nutzt
`redeemed` als `outcome_field`-Default.

**Attributionsregel (ENTSCHIEDEN Startwert, Runde 2 Nr. 16):** Ein `offer_redeemed`
(oder bei `wallet_auto` ein `purchase` beim `merchant_id` des Angebots) zählt als
Outcome einer Ausspielung `sent_at`, wenn
`sent_at ≤ redeemed_at ≤ min(sent_at + attribution_window_days, valid_until)` mit
`attribution_window_days = 14` aus der Governance-Policy. Mehrere Ausspielungen
desselben Angebots an dieselbe Person: die **letzte** vor der Einlösung erhält die
Attribution (last-touch, `[STRUKTUR]`). `src/attribution.py::attribute_outcomes(decision_log_rows, outcome_events, *, policy)`
schreibt `realized_outcome.redeemed = True/False` und `attribution_basis`
zurück in den Decision-Log; Zeilen ohne abgelaufenes Fenster bleiben
`realized_outcome.pending = True` und werden von `offline_learning` ignoriert.

### 4.7 Partner-Grenze (neu in 1.1)

Partner (z. B. Restaurants) sind **externe Dritte** außerhalb des
Trust-Boundary. Verbindlich:

1. Partner erhalten **niemals** `subject_id`, Signale, Entscheidungsdatensätze oder re-identifizierbare Daten. Kein Export-Pfad aus `batch_runner`, `outcome_store`, `outreach_export` oder dem Dashboard darf an einen Partner adressiert sein.
2. **Aggregierte Zielgruppengrößen:** `src/partner_export.py::build_partner_audience_summary(decisions, *, merchants, min_group_size=50)` liefert pro `(partner_id, offer_id)` nur `audience_size`, `selected_method_distribution` (nur Methodenname → Anzahl) und, nach Lauf, `redemption_count`/`redemption_rate`. Jede Zelle mit `audience_size < min_group_size` `[EXPERT_PRIOR]` wird als `"<50"` unterdrückt (k-Anonymität); Methodenverteilungen werden nur ausgegeben, wenn jede Methode ≥ `min_group_size` Personen hat, sonst nur die Gesamtzahl.
3. **Anonymisierte Ausspielliste (nur `redemption_mode == "partner_code"`):** Wenn ein Partner Gutscheine selbst einlösen muss, erzeugt die Plattform pro `(subject_id, offer_id)` einen **einmaligen Zufallscode** (`secrets.token_urlsafe(12)`, keine Ableitung aus `subject_id`, keine HMAC-Verknüpfung). Die Zuordnung `code → subject_id` liegt ausschließlich im `LocalVaultStore` (bestehend, actor/reason/approval-gated). Der Partner erhält nur `[{"voucher_code", "offer_id", "valid_until"}]`. Einlösungen kommen als `(voucher_code, redeemed_at)` zurück und werden plattformseitig zu `offer_redeemed`-Ereignissen aufgelöst.
4. Die Ausspielung an den Kunden erfolgt weiterhin über `outreach_export` (Re-Identifikation nur dort, bestehend).
5. Test AC20 prüft, dass `partner_export` keine Spalte außerhalb der Allowlist `{partner_id, offer_id, audience_size, selected_method_distribution, redemption_count, redemption_rate, voucher_code, valid_until}` schreibt und dass kein Wert einem `subject_id`-Muster (`^sub_[0-9a-f]{16}$`) entspricht.

### 4.8 Holdout-Zuweisung (ENTSCHIEDEN, Q8)

`src/holdout.py::assign_experiment_group(subject_id, *, campaign_id, holdout_ratio=0.10) -> "control" | "treatment"`:
deterministisch über `int(hmac_sha256(campaign_id, subject_id)[:8], 16) / 2**32 < holdout_ratio`.
Der Schlüssel ist `campaign_id` (kein Secret nötig; Zweck ist Reproduzierbarkeit, nicht Geheimhaltung).
Der Batch-Runner setzt `row["experiment_group"]` **vor** `decide_for_subject()`, sofern das Feld nicht bereits aus dem CRM gesetzt ist (CRM-Wert gewinnt und wird in `BatchResult.experiment_group_source` ausgewiesen). Die bestehende Logik (`control_group`-Blocker → `no_action`) bleibt unverändert. `holdout_ratio` ist `[EXPERT_PRIOR]` und Pflichtfeld der Kampagnen-Config.

### 4.9 Kampagnen-Config (Pflichtfelder, Validierung vor Batch-Start)

```json
{
  "campaign_id": "restaurants_q4_2026",
  "target_category": "restaurant",
  "target_merchant_id": null,
  "target_behavior_type": "adoption",
  "holdout_ratio": 0.10,
  "allowed_methods": ["gain_frame", "timely_reminder", "progress_feedback", "default", "social_proof", "transparency_explanation"],
  "decision_model": {"calibration_acknowledged": true},
  "no_action_baseline": null,
  "recommender": {"max_merchants_per_subject": 5, "max_offers_per_subject": 3, "max_failure_ratio": 0.05, "user_label_allowlist": [], "subject_key_version": "v1"},
  "governance": {"manipulation_review_approved_methods": []},
  "governance_policy_path": "config/governance_policy.json",
  "channels": ["app_push", "email"],
  "content_language": "de",
  "targeting_mode": "mixed",
  "mode": "shadow",
  "paused": false,
  "run_timestamp": "2026-10-10T00:00:00Z"
}
```

Neu in 1.3: `targeting_mode ∈ {retention, discovery, mixed}` (4.1, Pflicht);
`mode ∈ {shadow, live}` (4.16, Pflicht; `shadow` = Entscheidungen, Review-Pack
und Decision-Log werden erzeugt, **kein** Outreach-Export, keine
`nudge_sent`-Ereignisse); `paused: bool` (4.16). `partner_method_review` ist
**kein** Kampagnenfeld mehr, sondern Teil der Governance-Policy (Befund S4),
weil der Katalog-Import (4.12) außerhalb eines Kampagnenkontexts läuft und die
Prüfung sonst nicht ausführbar wäre. Das Beispiel oben lässt `goal_setting`,
`commitment`, `cognitive_ease`, `simplification`, `just_in_time_intervention`
bewusst weg: diese Mechanismen stammen aus dem Produkt-Aktivierungskontext
und haben im Gutschein-Kontext keinen klaren Auslöser (Befund S5); sie bleiben
im Registry und können pro Kampagne aktiviert werden, sind aber nicht Teil des
Beispiel-Defaults.

Kanäle (ENTSCHIEDEN, Runde 2 Nr. 18): Plattform-Marke, Deutsch, `app_push` und
`email`. Pro Person liefert das CRM `channels_available: list[str]`; der
Batch-Runner berechnet `row["reachable_channels"] = [c for c in config.channels if c in channels_available]`
(Reihenfolge aus `config.channels` = Priorität). **Korrigiert in 1.3 (Befund
S3):** Ist `reachable_channels` leer oder fehlt `channels_available`, ist das
ein **Eligibility-Blocker** `no_channel_available` → `no_action` für diese
Person, nicht nur `channel_fit = 0.0`. Begründung: Mit Fit-Nullung bliebe die
Person wählbar, und der Outreach-Export würde eine nicht erreichbare Person
ausspielen wollen. `row["channel_allowed"] = True` wird nur bei nicht-leerer
Liste gesetzt, sodass `reward._channel_fit()` unverändert bleibt. Der
gewählte Kanal pro Person ist `reachable_channels[0]` (4.15). Der
Content-Agent erhält genau ein `BrandProfile` (Plattform), nie eine
Partnerstimme; Varianten pro `(offer, method, channel)` (Segment-Definition in 4.15).

`batch_runner.validate_campaign_config()` lehnt ab (Status `hold`,
`campaign_config_incomplete:<feld>`), wenn `campaign_id`, `target_category`,
`target_behavior_type` (ENTSCHIEDEN, Q11: kein globaler Default), `holdout_ratio`,
`allowed_methods`, `decision_model.calibration_acknowledged`, `targeting_mode`
oder `mode` fehlen; `campaign_config_invalid:sensitive_category`, wenn
`target_category` in `governance_policy.sensitive_categories` liegt;
`campaign_paused`, wenn `paused: true`.
`governance.manipulation_review_approved_methods` setzt
`manipulation_governance_review = True` im Kontext **nur** für die gelisteten
Methoden (ersetzt das bisherige pauschale Personenfeld).

### 4.10 Governance-Policy (neu in 1.2, Auflage aus Runde 2 Nr. 1)

Datei `config/governance_policy.json`, geladen von `src/governance_policy.py::load_governance_policy(path) -> GovernancePolicy`,
versioniert über `policy_version`, in jede `SubjectDecision` und jeden
`BatchResult` gestempelt. Sie ist der **einzige** Ort, an dem Stakeholder-,
Vulnerabilitäts- und Consent-Logik parametrisiert wird. `reward_policy_blockers()`
liest die Werte über den Personenkontext (der Batch-Runner kopiert sie unter
`context["governance_policy"]`), die Funktionssignatur bleibt unverändert.

```json
{
  "policy_version": "governance_policy_v1_consumer_wallet",
  "stakeholders": ["platform"],
  "timezone": "Europe/Berlin",
  "contact_cap": {"count": 3, "period": "calendar_month"},
  "fatigue_hold_threshold": 0.75,
  "vulnerability": {
    "unknown_policy": "no_action",
    "rule": null,
    "override_approval_ref": null
  },
  "consent": {
    "contact_gate_field": "consent",
    "profiling_gate_enabled": false,
    "profiling_gate_field": "consent_recommender_profiling",
    "profiling_basis": "upstream_double_opt_in"
  },
  "attribution_window_days": 14,
  "approver_role": "campaign_owner",
  "partner_min_group_size": 50,
  "partner_method_review": {},
  "sensitive_categories": ["apotheke", "gesundheit", "religion", "gluecksspiel", "erotik"],
  "natural_progress_prior": 0.42,
  "retention": {"decision_log_days": 365, "gorse_feedback_days": 365, "outreach_manifest_days": 365},
  "double_opt_in": {"field": "double_opt_in_confirmed", "review_group_field": "crm_export_batch"},
  "anomaly_thresholds": {"no_action_share_delta": 0.20, "selected_action_share_delta": 0.25}
}
```

Neu in 1.3: `partner_method_review` (aus der Kampagnen-Config hierher
verschoben, Befund S4; Schema `{partner_id: [method, …]}`), `sensitive_categories`
(4.1, Pflichtfeld, Liste darf leer sein, muss aber vorhanden sein),
`natural_progress_prior` (3.5, Befund S2), `retention` (4.14; Gorse-Config
`positive_feedback_ttl` wird daraus gesetzt, heute wäre der Gorse-Default 0 =
unbegrenzt), `double_opt_in` (4.13), `anomaly_thresholds` (4.16).

**Sicherheitsboden, bewusst nicht konfigurierbar (Befund S4b):** Folgende
Konstanten bleiben hart im Code und sind von der Policy **nicht** erreichbar,
weil sie die Untergrenze der Methoden-Sicherheit definieren:
`PROHIBITED_BEHAVIORAL_TECHNIQUES`, `HUMAN_REVIEW_METHODS`,
`MANIPULATION_SENSITIVE_METHODS`, `INTERVENTION_RISK_TIERS`, der
Methoden-Fatigue-Block bei `≥ 0.55` für `loss_frame`/`timely_reminder`/`just_in_time_intervention`,
die Gates in `evaluate_behavioral_method()`, die Hard-Blocker
`vulnerability_flag is True`, `consent is not True`, `opt_out`, `consent_withdrawn`,
`control_group`. Die Policy kann nur hinzufügen (z. B. weitere
`sensitive_categories`) oder verschärfen (z. B. `fatigue_hold_threshold` < 0.75).
`stakeholders`-abhängige Lockerungen existieren in v1 nicht.

Regeln (alle fail-closed):

| Feld | Zulässige Werte | Verhalten |
|---|---|---|
| `stakeholders` | Liste aus `{"platform", "employer", "partner"}` | v1 nur Information und Validierung; `"employer"` erzwingt `vulnerability.rule != null` und `consent.contact_gate_field` ≠ `"consent"` (Arbeitgeber-Fall braucht eigene Consent-Semantik; Validierung schlägt sonst fehl). Keine weitere Logik in v1. |
| `contact_cap` | `count ≥ 1`, `period ∈ {"calendar_month", "rolling_30_days"}` | ersetzt `frequency_cap` (Default 3) und das Zeitfenster für `recent_nudge_count` (3.5). |
| `vulnerability.unknown_policy` | `"no_action"` (Default, ENTSCHIEDEN Nr. 13) oder `"treat_as_not_vulnerable"` | Letzteres ist nur gültig, wenn `override_approval_ref` auf einen gültigen `approval.evaluate_approval()`-Datensatz mit Scope `"governance_policy"` zeigt und `rule != null` (es muss eine dokumentierte Regel geben, warum Unbekannt unbedenklich ist). Sonst Validierungsfehler. |
| `vulnerability.rule` | `null` oder `{"field": str, "operator": "eq|lt|gt|in", "value": ...}` | Wird vom Batch-Runner **vor** `decide_for_subject()` ausgewertet und setzt `vulnerability_flag` nur, wenn das Feld fehlt; ein vorhandenes CRM-Flag gewinnt immer. |
| `consent.profiling_gate_enabled` | bool | `false` = Gate 4.2 Nr. 5 inaktiv (aktueller Fall). `true` = aktiv. Umschalten ist eine Policy-Versionsänderung, kein Code-Change. |
| `attribution_window_days` | 1..90 | 4.6 |
| `partner_min_group_size` | ≥ 20 | 4.7 (kleinere Werte sind Validierungsfehler) |

Ohne Policy-Datei lädt `load_governance_policy()` die obigen Defaults mit
`policy_version = "governance_policy_default_conservative"`; es gibt keine
Möglichkeit, über Personenfelder (`frequency_cap`, `fatigue_hold_threshold`
im Row) die Policy zu lockern: Row-Werte werden nur akzeptiert, wenn sie
**strenger** sind als die Policy, sonst ignoriert und in `BatchResult.policy_override_rejections`
gezählt.

### 4.11 Identitäts-Check vor Pseudonymisierung (neu in 1.2, Runde 2 Nr. 9)

Ob eine über alle Locations stabile Kunden-ID existiert, ist OFFEN. Verbindlich:
Der Batch-Runner ruft vor `pseudonymize_customer_rows()` die neue Funktion
`pii_vault.verify_identity_stability(rows, identity_fields) -> IdentityCheck` auf:

- Jede Zeile (Ereignisse **und** CRM-Flags) muss das konfigurierte Identitätsfeld
  nicht-leer tragen; fehlende Zeilen werden gezählt (`rows_without_identity`).
- Die Quellen `events`, `crm_flags`, `exposure_log` müssen **dasselbe**
  Identitätsfeld verwenden (`config.identity_field`, ein Pflichtfeld). Ein
  abweichendes Feld pro Quelle ist ein Fehler, kein Mapping.
- Verhältnis `rows_without_identity / rows_total > 0.0` → `BatchResult.status = "hold"`,
  Reason `identity_unstable:<n>_rows_without_identity`. Keine Toleranz, kein
  Fallback auf `customer_id`-Defaults (die bestehende Fallback-Logik in
  `analysis_service._identity_fields()` wird für den Batch-Pfad **nicht**
  benutzt).
- Zusätzlich: Wenn dieselbe `subject_id` in den Ereignissen zwei verschiedene
  Werte in einem als `identity_attribute` markierten Feld trägt (z. B.
  `wallet_id`), wird das als `identity_conflict` gezählt und ab einem Konflikt
  `hold` ausgelöst.

Damit schlägt die Pseudonymisierung laut fehl und meldet, statt stillschweigend
eine instabile ID zu verwenden.

### 4.12 Katalog-CSV-Import (Ergänzung von Johannes, 2026-10-11, in Phase 4)

**Motivation:** Der Angebotskatalog (3.3) soll operativ per CSV-Upload gepflegt
werden können, mit **derselben** Validierung wie die JSON-Datei. Kein eigener
Phasenschritt; Zusatzaufwand ca. 1 Tag innerhalb Phase 4.

**Ein Validator für beide Wege `[STRUKTUR]`:** `src/offer_catalog.py` erhält
`validate_offer(offer: dict, *, merchants: MerchantRegistry, import_date: date, governance_policy: GovernancePolicy) -> list[str]`
(Liste von Reason-Codes, leer = gültig). Der JSON-Loader ruft ihn pro Eintrag
auf und wirft `OfferCatalogError` mit allen Codes; der CSV-Import ruft ihn pro
Zeile auf und sammelt `CsvRowError`. Es gibt keine zweite Prüflogik.

**Modul `src/catalog_csv_import.py`:**

```python
@dataclass(frozen=True)
class CsvRowError:
    row_number: int            # 1-basiert, Kopfzeile = 1
    offer_id: str | None
    field: str
    reason: str

@dataclass(frozen=True)
class CsvImportResult:
    valid: bool
    offers: tuple[dict, ...]   # vollständige OfferCatalog-Einträge nach Schema 3.3; leer wenn valid=False
    errors: tuple[CsvRowError, ...]
    row_count: int
    import_id: str             # audit_lineage.new_run_id()
    file_sha256: str
    catalog_version: str       # ISO-8601 UTC des Imports, wird zur catalog_version

def parse_catalog_csv(file_bytes: bytes, *, import_date: date) -> CsvImportResult: ...
def validate_catalog_rows(rows: list[dict], *, merchants, import_date, governance_policy) -> CsvImportResult: ...
def write_catalog_version(result: CsvImportResult, *, path: Path, actor: str) -> Path: ...  # ValueError wenn not result.valid
```

**CSV-Format `[ENGINEERING]`:** UTF-8, BOM wird toleriert und entfernt.
Spaltentrenner wird per `csv.Sniffer` **nur** zwischen `,` und `;` erkannt
(deutsche Excel-Exporte liefern `;`). Listen innerhalb einer Zelle sind
**ausschließlich** mit `|` getrennt (ENTSCHIEDEN: Pipe, nicht Komma, wegen
Konflikt mit dem Spaltentrenner). Booleans: `true|false|1|0|ja|nein`
(case-insensitiv); alles andere `invalid_signal_value`. Zahlen mit `.` oder `,`
als Dezimaltrenner. Maximale Dateigröße 5 MB.

| Spalte | Entspricht (3.3) | Pflicht |
|---|---|---|
| `offer_id` | `offer_id` | ja |
| `merchant_id` | `merchant_id` (muss im Merchant-Register existieren) | ja |
| `partner_id` | `partner_id` | ja |
| `source` | `source ∈ {internal, partner}` | ja |
| `redemption_mode` | `redemption_mode ∈ {wallet_auto, partner_code}` | ja |
| `title_internal` | `title_internal` | ja |
| `categories` | `categories` (Pipe-Liste) | ja |
| `allowed_methods` | `allowed_methods` (Pipe-Liste, ⊆ `action_methods()` ohne `no_action`) | ja |
| `valid_from`, `valid_until` | gleichnamig, ISO-Datum `YYYY-MM-DD` | ja |
| `requires_human_review` | gleichnamig (bool) | ja bei `source=partner`, sonst Default `false` |
| `deadline_pressure`, `positive_outcome_salience` | `offer_signals.*` (float [0,1]) | nein |
| `truthful_loss`, `unconditional_benefit_given`, `default_available`, `trigger_event_available` | `offer_signals.*` (bool) | nein |
| `contraindication_<feld>` (beliebig viele) | `contraindications.<feld>` | nein |
| `gorse_label_<key>` (beliebig viele) | `gorse_labels.<key>` | nein |

**Validierungsregeln (Reason-Codes, alle aus `validate_offer`, zeilenweise):**

| Reason | Bedingung |
|---|---|
| `missing_required_field` | Pflichtspalte leer oder fehlt |
| `unknown_column` | Spalte entspricht keinem Schema-Feld und keinem `contraindication_*`/`gorse_label_*`-Präfix (fail-closed: Tippfehler in Signalnamen dürfen nicht stumm verschwinden) |
| `duplicate_offer_id` | `offer_id` mehrfach in derselben Datei (beide Zeilen werden markiert) |
| `unknown_merchant` | `merchant_id` nicht im Register oder dort `active: false` |
| `unknown_method` | Methode nicht in `action_methods()` |
| `reserved_method_no_action` | `no_action` in `allowed_methods` (wird zur Laufzeit immer ergänzt, gehört nicht in den Katalog) |
| `partner_requires_human_review` | `source=partner` und `requires_human_review != true` |
| `partner_method_not_reviewed` | `source=partner` und Methode aus `HUMAN_REVIEW_METHODS` ohne Eintrag in `governance_policy.partner_method_review[partner_id]` (Policy-Scope, nicht Kampagne; Befund S4) |
| `sensitive_category_merchant` | `merchant_id` gehört zu einem Merchant mit einer Kategorie aus `governance_policy.sensitive_categories` (4.1) |
| `invalid_enum` | `source` oder `redemption_mode` außerhalb der zulässigen Werte |
| `invalid_date_range` | Datum nicht parsebar oder `valid_from > valid_until` |
| `expired_on_import` | `valid_until < import_date` (Johannes: abgelaufene Angebote werden nicht importiert; zur Laufzeit bleibt zusätzlich `blocked:expired` aus 3.3 bestehen) |
| `invalid_signal_value` | Signalwert außerhalb [0,1] bzw. kein Boolean |
| `unknown_signal` | Signalspalte, die nicht in der Katalog-Spalte von 2.5 steht |
| `security_flagged` | `security.leonidas_security_review({"external_content": title_internal})` liefert `block`/`hold` (Titel gelangen später in Content-Agent-Prompts) |

**Fail-closed, keine Teilübernahme (ENTSCHIEDEN):** Jede Zeile wird einzeln
geprüft und gemeldet; `valid` ist nur `True`, wenn **keine** Zeile einen Fehler
hat. `write_catalog_version()` wirft bei `valid=False` `ValueError` und schreibt
nichts. Bei `valid=True`: atomares Schreiben (`<path>.tmp` + `os.replace`) nach
`config/offer_catalog.json`, Kopie nach `vault/catalog/versions/<catalog_version>.json`
(Rollback = Kopie zurück), und eine Zeile in `vault/catalog/import_log.jsonl`
mit `import_id`, `catalog_version`, `actor`, `row_count`, `file_sha256`,
`replaced_catalog_version`. Ein leerer Import (nur Kopfzeile) ist **gültig**
und erzeugt den leeren Katalog aus 3.3.

**Minimale Upload-Oberfläche (intern, stdlib-only):** Erweiterung von
`src/api.py` (bestehender `http.server`), gebunden an `127.0.0.1`:

- `GET /catalog/upload`: eine HTML-Seite (Dateiauswahl, Hochladen-Button, Ergebnisbereich). Die Seite sendet die Datei per Inline-JavaScript `fetch` als **roher Body** mit `Content-Type: text/csv` (kein Multipart; die stdlib hat seit Python 3.13 keinen Multipart-Parser mehr, und ein eigener wird nicht gebaut).
- `POST /catalog/upload` (Body `text/csv`, optional Header `X-Catalog-Actor`, Default `"local_operator"`): ruft `parse_catalog_csv`, bei `valid=True` zusätzlich `write_catalog_version`. Antwort JSON: `{"valid", "row_count", "imported": [offer_id…], "errors": [{"row_number","offer_id","field","reason"}…], "catalog_version"|null, "import_id"}`. HTTP 200 bei `valid=True`, 422 bei Fehlern, 413 über 5 MB.
- `GET /catalog/current`: aktueller Katalog als JSON mit `catalog_version`.
- Kein Auth-System über die bestehende interne Nutzung hinaus; kein Partner-/externer Zugriff; `0.0.0.0`-Bind ist für diese Endpunkte ein Konfigurationsfehler (`run_server` lehnt ab; `DEFAULT_HOST = "127.0.0.1"` bleibt).
- Größenlimit: neue Konstante `MAX_CATALOG_UPLOAD_BYTES = 5_000_000` nur für `POST /catalog/upload`; das bestehende `MAX_REQUEST_BYTES = 2_000_000` für `/analyze` bleibt unverändert.

### 4.13 Double-Opt-in-Review (neu in 1.3, Vorgabe von Johannes)

**Problem:** Das Profiling-Gate ist deaktiviert, weil der Double-Opt-in
vorgelagert passiert. Das System verifiziert diese Annahme nirgends. Ein
Exportfehler beim Auftraggeber (Feld vergessen, Spalte umbenannt) würde
unbemerkt bleiben. Deshalb ein Mensch-Review-Schritt mit **drei Zuständen und
drei Reason-Codes**, die im Betriebshandbuch getrennt erklärt werden:

| Zustand von `double_opt_in_confirmed` (Feldname aus `governance_policy.double_opt_in.field`) | Verhalten | Reason-Code |
|---|---|---|
| `True` | normale Verarbeitung | – |
| **fehlt** (Spalte fehlt oder Wert leer/`null`) | Entscheidung wird **berechnet**, aber als `pending_doi_review` markiert: kein Gorse-Sync, kein Outreach-Export, kein `nudge_sent`, bis ein Reviewer bestätigt. Betroffene Zeilen werden im Review-Pack unter "Double-Opt-in unbestätigt" **gruppiert** angezeigt. | `double_opt_in_unverified` |
| **`False`** | harter Block wie `missing_consent`: `no_action`, nicht über den Review-Dialog überschreibbar (ausdrückliche Willensäußerung, keine Datenlücke). | `double_opt_in_declined` |

**Gruppierung `[STRUKTUR]`:** Gruppenschlüssel ist `governance_policy.double_opt_in.review_group_field`
(Default `crm_export_batch`, ein Feld, das der Export pro Datei/Charge trägt).
Fehlt das Gruppenfeld, ist die Gruppe die einzelne Person. Eine Gruppe zeigt:
Anzahl Personen, Anteil an allen Zeilen, Beispiel-`subject_id`s (max. 5), die
Frage **"Is a Double Opt-in existing?"** und die Buttons **Yes** (grün) / **No**
(rot). Ein Reviewer darf nie "Yes für den ganzen Batch" klicken: Gruppen mit
mehr als `25 %` aller Zeilen `[EXPERT_PRIOR]` werden im Dialog zusätzlich mit
der Warnung "Exportfehler wahrscheinlich, bitte Datenquelle prüfen" markiert,
bleiben aber einzeln bestätigbar.

**Protokollierung:** Jede Antwort erzeugt über `approval.evaluate_approval()`
einen Datensatz mit Scope `"double_opt_in_confirmation"`, `linked_run_id`,
`actor`, `timestamp`, `reason` (Pflichttext, mindestens 10 Zeichen), Gruppenschlüssel
und `subject_count`. Die Antwort gilt **nur für diesen `run_id`** und wird in
`vault/doi_reviews/<run_id>.jsonl` abgelegt. `Yes` setzt die betroffenen
Zeilen auf `doi_review_approved` (Reason-Code bleibt in `reason_codes` als
Historie, Status wird freigegeben); `No` setzt `no_action` mit
`double_opt_in_denied_by_reviewer` (vierter Code, ebenfalls im Glossar).

**Folgen für die Schichten:** Zeilen mit `double_opt_in_unverified` werden im
laufenden Run **nicht** nach Gorse synchronisiert (4.2) und nicht exportiert
(4.15). Nach `Yes` werden sie im **nächsten** Lauf regulär behandelt; es gibt
keinen Nachlauf innerhalb desselben Runs (hält die Batch-Semantik
deterministisch). Für den Fall, dass der Auftraggeber das Feld dauerhaft nicht
liefert, trägt die Policy `double_opt_in.field: null` → dann gilt die
vorgelagerte Filterung als bestätigt, und jede Zeile erhält im Decision-Log
`doi_basis: "upstream_assumed"` (sichtbar in Review-Pack und Betriebshandbuch).

**Oberfläche:** `GET /review/doi?run_id=…` (intern, `127.0.0.1`, `src/api.py`):
Liste der Gruppen mit Frage und Buttons; `POST /review/doi` mit
`{run_id, group_key, decision: "yes"|"no", actor, reason}`. Dieselbe
Validierung wie die Kampagnenfreigabe (`run_id` muss existieren, Gruppe muss
im Run vorkommen, keine Doppelantwort ohne explizites `supersede: true`).

### 4.14 Löschung und Widerruf (neu in 1.3, Befund S6b)

Fehlte vollständig: Was passiert, wenn eine Kundin die Einwilligung widerruft
oder Löschung verlangt? Heute gibt es die Blocker `opt_out` und
`consent_withdrawn` im Reward-Pfad und "deleted/expired subject"-Prüfungen im
Outreach-Export, aber keine Propagation nach Gorse, Decision-Log oder
Outreach-Manifest.

`src/subject_erasure.py::erase_subject(subject_id, *, reason, actor, gorse_client, outcome_store, policy) -> ErasureReport`:

1. Gorse: `DELETE /api/user/{subject_id}` und Löschung aller Feedback-Zeilen des Users (4.1).
2. `LocalOutcomeStore`: alle Zeilen der `subject_id` werden auf `status = "erased"` gesetzt (kein physisches Entfernen aus dem JSON nötig, aber `load_rows()` liefert sie nie mehr; `summary()` zählt sie unter `erased_rows`).
3. Decision-JSONL vergangener Läufe ist append-only; die `subject_id` wird in `vault/erasure/erased_subjects.json` eingetragen, und **jede** Leseroutine (`review_pack`, `partner_export`, `attribution`, `offline_learning.load_calibration_dataset`, Outreach-Export) filtert gegen diese Liste. `scripts/check_runbook.py` prüft nicht, aber AC35 prüft, dass alle genannten Leser filtern.
4. Vault (`LocalVaultStore`): bestehender Löschpfad, unverändert.
5. Protokoll über `approval.evaluate_approval()` mit Scope `"subject_erasure"` (Akteur, Grund, Zeitstempel, Anzahl gelöschter Gorse-Feedbacks).

Auslöser: Ereignistyp `consent_withdrawn` im Ereignisstrom (3.5, neuer achter
Typ) oder manueller Aufruf `scripts/erase_subject.py --subject-id …`. Der
Batch-Runner ruft `erase_subject()` für jede `consent_withdrawn`-Person **vor**
dem Gorse-Sync auf. Retention: Decision-Log, Outreach-Manifest und
Gorse-Feedback laufen nach `governance_policy.retention` ab (Default 365 Tage
`[EXPERT_PRIOR]`); die bestehende 90-Tage-Retention des `LocalOutcomeStore`
wird auf `retention.decision_log_days` umgestellt.

### 4.15 Content → Outreach: Variantenzuordnung und Exposure-Rückfluss (neu in 1.3, Befund S8)

Bisher nicht definiert: wie eine `SubjectDecision` zu einem konkreten Text und
Kanal wird, und wie die Ausspielung zurück in den Ereignisstrom kommt. Ohne
den Rückfluss würden `recent_nudge_count`, `fatigue_signal` und damit die
Kontaktgrenze von 3 pro Monat **nie** greifen, weil der Signal-Builder nur
sieht, was als Ereignis zurückkommt.

**Segment-Definition `[STRUKTUR]` v1:** Es gibt **keine** verhaltensbasierte
Segmentierung für Content. `segment = (offer_id, method, channel)`. Pro Tupel
erzeugt der Content-Agent drei Varianten, der Reviewer wählt genau eine
(`variant_id`), die menschliche Freigabe bindet sie an die Kampagne. Datei
`vault/content/<campaign_id>/approved_variants.json` mit Schema
`{"(offer_id, method, channel)": {"variant_id", "approved_by", "approved_at", "text_hash"}}`.

**Outreach-Manifest:** Für jede `SubjectDecision` mit `selected_action != no_action`,
`mode == live`, nicht `pending_doi_review`, nicht `erased`, erzeugt der
Batch-Runner eine Manifestzeile
`{run_id, subject_id, offer_id, merchant_id, method, channel = reachable_channels[0], variant_id, planned_at}`
in `vault/outreach/<run_id>.manifest.jsonl`. Fehlt für das Tupel eine
freigegebene Variante → Zeile erhält `no_approved_variant` und wird **nicht**
exportiert (Batch-Status `partial`, Zähler `decisions_without_variant`). Der
bestehende `outreach_export` liest das Manifest und re-identifiziert wie heute.

**Exposure-Rückfluss, zweistufig (fail-closed):**

1. Sofort beim Export schreibt der Batch-Runner pro Manifestzeile ein Ereignis `offer_received` mit `source_id = "outreach_manifest"`, `source_confidence = 0.6`, in den eigenen Ereignisstrom (`vault/outreach/<run_id>.events.jsonl`). Damit zählt die Kontaktgrenze ab dem nächsten Lauf **auch dann**, wenn der Auftraggeber keine Zustellbestätigung liefert (konservativ: geplant = kontaktiert).
2. Liefert das Ausspielsystem des Auftraggebers Zustellungen/Öffnungen/Klicks zurück (Schnittstelle: Datei oder JSON mit `{subject_id | voucher_code, offer_id, event_type ∈ {delivered, opened, clicked}, occurred_at}`), überschreibt der Signal-Builder die Manifest-Ereignisse mit den bestätigten (`source_confidence = 0.9`), und `fatigue_signal.ignored_ratio` wird erst damit sinnvoll. Fehlt die Rückmeldung für einen vergangenen Lauf vollständig, setzt der nächste `BatchResult` das Flag `exposure_feedback_missing: [run_id, …]`, sichtbar im Review-Pack.

### 4.16 Shadow-Modus, Pause, Anomalie-Flags (neu in 1.3, Befund S9)

- `mode = "shadow"` (4.9): vollständiger Lauf ohne Outreach-Export, ohne Manifest-Ereignisse, ohne Gorse-Write-back. Pflicht für die ersten zwei Läufe auf echten Daten (Prozessregel im Betriebshandbuch; technisch erzwungen über `governance_policy.min_shadow_runs = 2` `[EXPERT_PRIOR]`: ein `live`-Lauf wird abgelehnt mit `shadow_runs_required:<n>`, solange weniger als `n` abgeschlossene Shadow-Läufe derselben `campaign_id` im Decision-Log stehen).
- `paused = true`: Batch endet sofort mit `hold`, `campaign_paused`. Das ist der Not-Aus pro Kampagne; er braucht keinen Code-Zugriff.
- Anomalie-Flags im `BatchResult` (kein Block, nur sichtbar): Vergleich mit dem letzten abgeschlossenen Lauf derselben Kampagne: `no_action`-Anteil ändert sich um mehr als `anomaly_thresholds.no_action_share_delta`; Anteil einer `selected_action` ändert sich um mehr als `selected_action_share_delta`; `candidate_fetch_failures > 0`; `exposure_feedback_missing` nicht leer; `doi_unverified_share > 0.25`. Flags erscheinen oben im Review-Pack. Erste Läufe ohne Vorlauf haben keine Delta-Flags.

### 4.17 Kategorie-Scope der Gorse-Empfehlung (Ergänzung von Johannes, 2026-10-23, OFFEN)

**Befund:** Der Gorse-Aufruf in 4.1 setzt `category=<target_category>`, wenn die
Kampagne eine Zielkategorie hat. Das bindet jede Kampagne an genau eine
Kategorie und verhindert, dass Gorses kollaboratives Filtern
kategorieübergreifende Zusammenhänge nutzt, die rein aus dem Kaufverhalten
entstehen (z. B. "Personen mit hoher Kino-Kauffrequenz kaufen auch
überdurchschnittlich oft bei Restaurant X", ohne dass diese Verbindung irgendwo
explizit modelliert wurde). Das ist keine technische Grenze von Gorse — die
zugrunde liegende Funktion `_recommend(..., categories: list[str] | None)`
akzeptiert bereits `categories=None` für kategorieoffene Empfehlungen —
sondern eine bisher nicht bewusst getroffene Konfigurationsentscheidung.

**Vorschlag:** Neues Pflichtfeld in der Kampagnen-Config (4.9):
`category_scope: "strict" | "cross_category"`, Default `"strict"`
(unverändertes heutiges Verhalten, keine stille Verhaltensänderung).
Bei `"cross_category"` wird `categories=None` an `_recommend()` übergeben,
Gorse sucht dann über alle Merchant-Kategorien hinweg; der restliche
Pfad (Katalog-Abgleich, Framing-Layer-Entscheidung) bleibt unverändert, da
dieser ohnehin pro Angebot/Methode entscheidet, nicht pro Kategorie.

**Status:** Offen — braucht vor Umsetzung eine Entscheidung, ob
`"cross_category"` für den ersten Piloten überhaupt gebraucht wird, oder ob
`"strict"` als einzige Option vorerst ausreicht (dann entfällt das Feld,
und dieser Abschnitt bleibt dokumentierte, bewusst vertagte Option für
später).

### 4.18 Ticket-Textanalyse als Signalquelle (Ergänzung von Johannes, 2026-10-26, GEPLANT — Teil 2, noch nicht umgesetzt)

**Ziel:** `resistance_signal` und `uncertainty_signal` zusätzlich aus
Support-Ticket-Text anreichern, nicht nur aus Transaktionsverhalten (4.19).
**Ausdrücklich nicht Ziel:** Persönlichkeits-/Big-Five-Tendenzen aus
Ticket-Text ableiten — das ist nach `docs/CUSTOMER_MODEL_RESEARCH_GATE.md`
("Personality From Digital Traces", Prohibited Inference) hart gesperrt und
bleibt es. Die Ausgabe folgt stattdessen ausschließlich dem im selben
Dokument erlaubten Muster ("Allowed Profile Presentation"): beobachtetes
Verhalten benennen ("data-inferred: erhöhter Widerstand erkannt"), nie ein
Persönlichkeits-Label ("introvertiert").

**Pipeline:**
```
Ticket-Rohtext
  → Presidio (microsoft/presidio, Open Source) — PII-Bereinigung im Freitext
  → StructuredModelProvider (bestehende Abstraktion, src/model_provider.py)
       Anbieter wählbar: Claude- oder OpenAI-Adapter, beide implementieren
       dasselbe StructuredModelProvider-Protokoll (generate_structured()).
       Modell-Tier "small" (z. B. Haiku-Klasse), strukturierte Extraktion:
       { complains_about_frequency: bool, explicit_opt_out_request: bool,
         unresolved_question_repeated: bool, sentiment: float[-1,1] }
  → Aggregation pro subject_id, zeitgewichtet wie alle anderen Signale
  → resistance_signal: ergänzt (nicht ersetzt) die transaktionsbasierte
    Herleitung aus 4.19, z. B. additiv bei complains_about_frequency /
    explicit_opt_out_request
  → uncertainty_signal: aus unresolved_question_repeated, Anzahl Tickets
    zum selben Thema im recent_window
```

**Governance:** Neues Dokument `docs/TICKET_SIGNAL_RESEARCH_GATE.md`
(Geschwister-Dokument zu `CUSTOMER_MODEL_RESEARCH_GATE.md`), Status
`research_candidate` für beide Signale bis zur ersten Validierung gegen
echte Ticket-Daten — gleicher Status wie IPIP Big Five / Regulatory Focus
im bestehenden Gate, nicht `active_hypothesis_framework`.

**Datenvertrag (neu, analog zu Tabelle 3.5):** Ticket-Ereignis braucht
mindestens `subject_id`, `observed_at`, `ticket_id`, `raw_text`. Freitext
nie ungeprüft weiterverarbeiten — Presidio-Schritt ist Pflicht, nicht
optional.

**Status:** Geplant, nicht gebaut. Aufwand ca. 2–3 Wochen (Presidio-Anbindung
2–3 Tage, Claude-/OpenAI-Adapter je ca. 1 Tag, Extraktions-Pipeline 3–4 Tage,
Mapping + Zitier-/Kalibrierungs-Disziplin 3–4 Tage, Tests 2–3 Tage). Braucht
echte Ticket-Daten zum Testen, bevor Umsetzung beginnt.

### 4.19 `resistance_signal`: Korrektur der stillen Null (Ergänzung von Johannes, 2026-10-26, UMGESETZT)

**Befund:** `resistance_signal` war bisher pauschal `absent` (nicht
ableitbar aus Transaktionsdaten laut 3.5). Da es in mehreren
`FIT_SCORE_SPEC_V2`-Methoden als Dämpfer eingetragen ist (`social_proof`,
`reciprocity`, `progress_feedback`) und ein fehlender Dämpfer nach der
Rechenregel als `0` zählt, hat das System bislang für **jede** Person
implizit "kein Widerstand" angenommen — eine stille, unbegründete Annahme,
keine neutrale Lücke.

**Korrektur (umgesetzt in `src/signal_builder.py`):**
```
resistance_signal = ignored_ratio   (dieselbe Größe, die fatigue_signal
                                      bereits aus offer_received ohne
                                      offer_clicked/offer_redeemed
                                      innerhalb 14 Tagen berechnet)
```
Nur gesetzt, wenn Exposures vorliegen — sonst weiterhin `absent`, nie
stillschweigend `0`. Zitiert als Reaktanz-Proxy (Brehm 1966,
*A Theory of Psychological Reactance*). Bewusst als **beobachtetes
Verhalten**, nicht als abgeleitetes Persönlichkeitsmerkmal eingeordnet —
damit im nach `docs/CUSTOMER_MODEL_RESEARCH_GATE.md` erlaubten Bereich.

**Bekannte Einschränkung, offen gelegt statt verschwiegen:** `resistance_signal`
und `fatigue_signal` teilen sich aktuell dieselbe zugrunde liegende Messgröße
(`ignored_ratio`) und sind damit kollinear — zwei verschiedene theoretische
Konstrukte (Ermüdung vs. Reaktanz), aber eine Datenquelle. Trennt sich erst,
sobald 4.18 (Ticket-Textanalyse) eine unabhängige zweite Quelle liefert.

---

## 5. Requirements

| ID | Requirement | Prüfbar über |
|---|---|---|
| R1 | Jede Person wird unabhängig entschieden; keine Zeile sieht Daten einer anderen. | AC1 |
| R2 | Gorse erhält ausschließlich Daten gemäß 4.2. | AC2, AC3 |
| R3 | Entscheidungseinheit ist `(subject_id, offer_id, method)`; `no_action` ist in jedem Offer-Ranking enthalten. | AC4 |
| R4 | Gorse-Scores beeinflussen niemals `action_fit`, `risk` oder `effect_evidence`. | AC5 |
| R5 | Leere Kandidatenmenge führt zu `no_action` mit `no_offer_candidates`, nie zum Gesamtkatalog. | AC6 |
| R6 | Recommender-Ausfall führt zu `hold`, nie zu ungefiltertem Lauf. | AC7 |
| R7 | Keine Methode erhält Fit ohne mindestens ein unterstützendes Signal. | AC8 |
| R8 | Fit-Richtung entspricht dem zitierten Mechanismus (insb. Goal-Gradient). | AC9 |
| R9 | Expertengewichte sind nur mit expliziter Kenntnisnahme (`calibration_acknowledged`) wirksam; Output trägt `calibration_status`. | AC10 |
| R10 | Kein synthetischer `no_action_baseline`; Status `unmeasured` wird ausgewiesen. | AC11 |
| R11 | Konfidenzintervalle verwenden Welch-t; kleine Stichproben werden gewarnt. | AC12 |
| R12 | 100 000 Zeilen werden ohne Trunkierung verarbeitet; Report-Anzeige bleibt begrenzt. | AC13 |
| R13 | Batch ist deterministisch bei aufgezeichneten Kandidaten. | AC14 |
| R14 | Parameterstörungen von ±25 % erzeugen keine unerklärten Ranking-Flips (Spec §13). | AC15 |
| R15 | Jede Entscheidung wird PII-sicher im Decision-Log erfasst; Live-Gewichte bleiben unberührt. | AC16 |
| R16 | Bestehende Produkt-Erfolgskriterien 1–10 aus `PRODUCT_VISION_V2.md` bleiben erfüllt. | gesamte bestehende Suite |
| R17 | Der Signal-Builder ist deterministisch, versioniert, liefert nur Werte in [0, 1], lässt nicht ableitbare Signale weg und erzeugt keine PII. | AC19 |
| R18 | Partner erhalten ausschließlich aggregierte, k-anonyme Daten oder unverknüpfbare Einmalcodes. | AC20 |
| R19 | Holdout-Zuweisung ist deterministisch, reproduzierbar und trifft die Quote. | AC21 |
| R20 | Ein Batch startet nicht ohne vollständige Kampagnen-Config; `gain_frame` ist ohne `target_behavior_type` unerreichbar. | AC22 |
| R21 | Gorse-Items sind Merchants; ein leerer Angebotskatalog ist ein gültiger Zustand und führt zu `no_action` für alle, nie zu einem Fehler. | AC23 |
| R22 | Stakeholder-, Vulnerabilitäts- und Consent-Logik sind ausschließlich über die Governance-Policy parametrisiert; Personenfelder können sie nur verschärfen; ohne Policy gilt die konservativste Einstellung. | AC26 |
| R23 | Fehlende oder quellenübergreifend inkonsistente Identität führt zu `hold` vor der Pseudonymisierung, nie zu einer stillschweigenden Ersatz-ID. | AC24 |
| R24 | Outcomes werden nur innerhalb des Attributionsfensters und last-touch zugeordnet; offene Fenster bleiben `pending`. | AC25 |
| R25 | Jeder Batch erzeugt ein Review-Pack (Zusammenfassung + 25 geschichtete Stichproben), an `run_id` gebundene Freigabe. | AC27 |
| R26 | CSV- und JSON-Katalog durchlaufen denselben Validator; ein Import mit mindestens einem Zeilenfehler übernimmt nichts; jede Übernahme ist versioniert, rückrollbar und im Import-Log nachvollziehbar. | AC28, AC29, AC30 |
| R27 | Ein Betriebshandbuch für den Betreiber beschreibt das gebaute System; jeder darin genannte Pfad, Befehl, Config-Schlüssel und Reason-Code existiert in der Implementierung, und jeder Reason-Code der Implementierung ist darin erklärt. | AC31 |
| R28 | Retention- und Discovery-Targeting sind getrennt wählbar; Retention ruft Gorse nicht auf; Discovery liefert nie bereits besuchte Merchants. | AC32 |
| R29 | Fehlender Double-Opt-in-Nachweis führt zu Mensch-Review pro Gruppe mit protokollierter Antwort; explizites `False` ist nicht überschreibbar; beide Zustände haben getrennte Reason-Codes. | AC33 |
| R30 | Eine nicht erreichbare Person wird nie ausgewählt; der gewählte Kanal ist deterministisch. | AC34 |
| R31 | Löschung/Widerruf propagiert nach Gorse, Outcome-Store und alle Leser vergangener Entscheidungen; Retention ist policy-gesteuert. | AC35 |
| R32 | Jede Ausspielung erzeugt sofort ein `offer_received`-Ereignis; Kontaktgrenzen wirken ab dem Folgelauf auch ohne Rückmeldung des Ausspielsystems. | AC36 |
| R33 | Live-Läufe sind erst nach der Mindestzahl Shadow-Läufe möglich; `paused` stoppt ohne Code-Zugriff; Anomalien werden sichtbar, blockieren aber nicht. | AC37 |
| R34 | Sensible Kategorien sind weder Trainingssignal noch Zielgruppe; Partner-Methodenfreigabe ist im Policy-Scope und beim Import prüfbar. | AC38 |

---

## 6. Akzeptanzkriterien (messbar, mit Testnamen)

| ID | Kriterium | Test (Datei::Name) | Phase |
|---|---|---|---|
| AC1 | Zwei Zeilen mit identischen Signalen, aber unterschiedlichen `offer_candidates`, erhalten voneinander unabhängige `offer_results`; Mutation einer Zeile nach Entscheidung ändert die andere nicht. | `tests/test_decide_for_subject.py::test_subjects_are_isolated` | 4 |
| AC2 | `build_gorse_users()` wirft bei Label außerhalb Allowlist, bei E-Mail-/Telefon-Pattern im Wert, bei Schlüssel aus `FORBIDDEN_LABEL_KEYS`. | `tests/test_gorse_sync.py::test_user_payload_rejects_pii_and_forbidden_labels` | 5 |
| AC3 | Jeder vom Client gesendete Payload (Mock-HTTP) enthält nur Schlüssel aus `{UserId, ItemId, Labels, Categories, IsHidden, Timestamp, FeedbackType, Value, Comment}` und `Comment == ""`. | `tests/test_gorse_client.py::test_outbound_payload_schema_is_minimal` | 5 |
| AC4 | Für jede Kandidatin enthält `offer_results[i].ranking` genau `allowed_methods(offer) ∩ config.allowed_methods ∪ {no_action}`; `no_action` fehlt nie. | `tests/test_decide_for_subject.py::test_every_offer_ranking_contains_no_action_and_only_allowed_methods` | 4 |
| AC5 | Zwei Läufe, identisch bis auf `score` (0.1 vs 0.9) derselben Kandidatin, liefern identische `action_fit`, `risk`, `effect_evidence` und `reward`. | `tests/test_decide_for_subject.py::test_gorse_score_never_changes_fit_risk_or_reward` | 4 |
| AC6 | `offer_candidates == []` → `selected_action == "no_action"`, `reason_codes == ["no_offer_candidates"]`, `offer_results == []`. | `tests/test_decide_for_subject.py::test_empty_candidates_yield_no_action_without_fallback` | 4 |
| AC7 | `GorseClient.ready()` False → `run_policy_batch` gibt `status == "hold"`, `rows_decided == 0`, Output-Datei leer. | `tests/test_batch_runner.py::test_recommender_unavailable_holds_batch` | 5 |
| AC8 | Für jede Methode ≠ `no_action`: Kontext ohne jedes Enabler-Signal → `status == "blocked"`; Kontext mit allen Enablern = 0.0 → `fit_score == 0.0`. | `tests/test_behavioral_methods.py::test_no_fit_without_signals_for_every_method` | 2 |
| AC9 | `progress_feedback`: Fit bei `activation_gap=0.2` > Fit bei `activation_gap=0.7`; `activation_gap=0.9` → blocked `no_progress_to_report`. Gleich für `progress_oriented_default`. | `tests/test_behavioral_methods.py::test_goal_gradient_direction` | 2 |
| AC10 | Person ohne `config.decision_model.calibration_acknowledged` → jede aktive Aktion `blocked` mit `calibration_not_acknowledged`; mit `True` → Output `calibration_status == "expert_prior_acknowledged"`. | `tests/test_reward.py::test_calibration_must_be_acknowledged_explicitly` | 2 |
| AC11 | Ohne `config.no_action_baseline`: `cold_start` läuft, Output `baseline_status == "unmeasured"`; mit `effect_evidence_samples` (evidence_based) → blocked `no_action_baseline_required`. | `tests/test_reward.py::test_unmeasured_baseline_is_disclosed_not_invented` | 2 |
| AC12 | `ab_mean_difference_ci` mit n=5/5 liefert `ci_method == "welch_t"`, `degrees_of_freedom ≈ 8`, Margin/SE ≈ 2.306 (±0.005), `small_sample_warning == True`; mit n=200/200 Margin/SE ∈ [1.96, 1.98] und Warnung False; `student_t_ppf` trifft die Tabellenwerte aus Anhang A. | `tests/test_simulation.py::test_welch_t_interval_matches_tables` | 1 |
| AC13 | `run_policy_batch` mit 100 000 synthetischen Zeilen (`NullCandidateProvider`, `chunk_size=500`) beendet mit `rows_decided == 100000`, `status == "completed"`, Peak-RSS < 500 MB `[ENGINEERING]`, Laufzeit < 15 min auf Entwickler-Laptop; Report-`segment_rows` hat ≤ 25 Einträge und `policy_rows_truncated == False`. Test ist mit `@unittest.skipUnless(os.environ.get("NUDGE_SCALE_TESTS"))` markiert; zusätzlich ein nicht-geskippter Lauf mit 2 000 Zeilen. | `tests/test_batch_runner.py::test_hundred_thousand_rows_without_truncation`, `::test_two_thousand_rows_default` | 3 |
| AC14 | Zwei Läufe mit `RecordedCandidateProvider`, gleichem `run_timestamp` → JSONL byte-identisch (SHA-256). | `tests/test_batch_runner.py::test_recorded_provider_is_deterministic` | 4 |
| AC15 | Sensitivitätstest nach Anhang B: Top-1-Flip-Rate ≤ 15 % je Einzelparameter-Störung `[EXPERT_PRIOR]`, und jede Flip-Zeile hat `|reward_1 − reward_2| ≤ 2·margin` (d. h. Flips treten nur in knappen Fällen auf). Ergebnis wird als `docs/SENSITIVITY_REPORT_<version>.md` abgelegt. | `tests/test_sensitivity.py::test_parameter_perturbation_flip_rate` | 2 |
| AC16 | Nach einem Batch-Lauf: `LocalOutcomeStore.summary().total_active_rows == rows_decided`; Snapshot von `ActionFitWeights()`, `RiskWeights()`, `DecisionWeights()`, `FIT_SCORE_SPEC_V2` vor/nach Lauf identisch. | `tests/test_batch_runner.py::test_decision_log_written_and_weights_untouched` | 6 |
| AC17 | Golden-Snapshot: Entscheidungen des 100-Personen-Samples nach Phase 2 entsprechen `tests/fixtures/decisions_100_v3.json`; `gain_frame` wird 0-mal ohne `target_behavior_type` gewählt. | `tests/test_decision_snapshot.py::test_hundred_person_snapshot_v3` | 2 |
| AC18 | Integration gegen echtes Gorse (Docker): Sync von 3 Usern, 2 Merchants, 4 `purchase`-Feedbacks; `recommend()` liefert ≤ K_m Merchants, alle im Merchant-Register; Expansion liefert nur Offers aus dem Katalog; `user_has_feedback()` korrekt. Geskippt ohne `GORSE_BASE_URL`. | `tests/test_gorse_integration.py::test_roundtrip_against_live_gorse` | 5 |
| AC19 | Signal-Builder: (a) gleiche Beobachtungen + gleiches `as_of` → identischer `SignalVector`; (b) alle numerischen Signale in [0, 1]; (c) Subjekt ohne `offer_clicked` hat **keinen** Schlüssel `friction_signal`; (d) Subjekt ohne Exposures hat `fatigue_signal == 0.0` und `recent_nudge_count == 0`; (e) `activation_gap` für 3 decayed Käufe in Zielkategorie bei `as_of` = letzter Kauf liegt in [0.0, 0.05]; (f) `as_row()` besteht `pii_vault.analytics_rows_are_pii_safe()`; (g) Referenzgruppe mit 49 Subjekten → `peer_reference_group_valid == False`, mit 50 → `True`. Pin-Werte für drei synthetische Historien in `tests/fixtures/signal_builder_pins.json`. | `tests/test_signal_builder.py::test_*` (sieben Tests, a–g) | 3b |
| AC20 | `build_partner_audience_summary`: Zelle mit 49 Personen → `"<50"`; Spalten exakt aus Allowlist 4.7; kein Wert matcht `^sub_[0-9a-f]{16}$`; Voucher-Codes sind über 10 000 Erzeugungen eindeutig und nicht aus `subject_id` ableitbar (gleiche `subject_id` zweimal → verschiedene Codes). | `tests/test_partner_export.py::test_k_anonymity_and_no_subject_ids`, `::test_voucher_codes_are_unlinkable` | 6 |
| AC21 | `assign_experiment_group` über 100 000 synthetische `subject_id`s mit `holdout_ratio=0.10` → Anteil `control` in [0.095, 0.105]; gleiche Eingabe zweimal → identische Zuweisung; andere `campaign_id` → andere Zuweisung für mindestens 5 % der Subjekte. | `tests/test_holdout.py::test_ratio_determinism_and_campaign_independence` | 4 |
| AC22 | Batch ohne `target_behavior_type` → `status == "hold"`, `campaign_config_incomplete:target_behavior_type`, 0 Zeilen entschieden; mit vollständiger Config und `target_behavior_type="detection"` → `gain_frame` in keiner Entscheidung `hypothesis`. | `tests/test_batch_runner.py::test_campaign_config_is_validated_before_start` | 4 |
| AC23 | Batch mit Katalog `offers: []` und `GorseCandidateProvider` (gemockt, liefert 5 Merchants) → alle Entscheidungen `no_action` mit `no_offer_candidates`, `AttachReport.merchants_without_offers == 5·rows`, Status `completed`. | `tests/test_batch_runner.py::test_empty_catalog_is_valid_state` | 4 |
| AC24 | `verify_identity_stability`: (a) eine von 1 000 Ereigniszeilen ohne Identitätsfeld → `hold`, Reason `identity_unstable:1_rows_without_identity`, keine `subject_id` erzeugt; (b) CRM-Datei mit `user_id`, Ereignisse mit `customer_id` → `hold`, `identity_field_mismatch`; (c) gleiche `subject_id` mit zwei `wallet_id`-Werten → `hold`, `identity_conflict`; (d) saubere Daten → `ok`, danach läuft die bestehende Pseudonymisierung unverändert. | `tests/test_identity_check.py::test_*` (vier Tests a–d) | 3b |
| AC25 | Attribution: Einlösung 13 Tage nach Ausspielung → zugeordnet; 15 Tage → nicht; `valid_until` nach 7 Tagen und Einlösung Tag 10 → nicht; zwei Ausspielungen Tag 0 und Tag 5, Einlösung Tag 8 → nur Tag-5-Zeile erhält `redeemed = True`; Zeile mit `sent_at + 14d > now` → `pending = True` und von `offline_learning.load_calibration_dataset` ausgeschlossen. | `tests/test_attribution.py::test_window_last_touch_and_pending` | 6 |
| AC26 | Governance-Policy: (a) ohne Datei → `policy_version == "governance_policy_default_conservative"`, `profiling_gate_enabled == False`, `unknown_policy == "no_action"`; (b) `unknown_policy = "treat_as_not_vulnerable"` ohne `override_approval_ref` → Validierungsfehler; (c) mit gültigem Freigabedatensatz und `rule` → Person ohne Flag wird aktiv entscheidbar; (d) Row mit `frequency_cap = 10` bei Policy `count = 3` → Policy gewinnt, `policy_override_rejections == 1`; Row mit `frequency_cap = 2` → Row gewinnt; (e) `stakeholders = ["employer"]` ohne `vulnerability.rule` → Validierungsfehler; (f) `profiling_gate_enabled = true` und Row ohne `consent_recommender_profiling` → kein Gorse-Sync, `profiling_consent_missing`. | `tests/test_governance_policy.py::test_*` (sechs Tests a–f) | 4 |
| AC27 | Review-Pack: Batch mit 2 000 Zeilen → `review_pack.sample` hat genau 25 Einträge, jede vorkommende `selected_action` mindestens einmal, gleiche `run_id` → identische Stichprobe; Markdown-Report enthält die 25 Zeilen und `governance_policy_version`; `evaluate_approval()` mit falscher `run_id` → ungültig. | `tests/test_batch_runner.py::test_review_pack_is_stratified_and_run_bound` | 4 |
| AC28 | CSV-Import (Johannes' fünf Tests): (a) unbekannte Methode → Zeile `unknown_method`, `valid=False`; (b) doppelte `offer_id` → beide Zeilen `duplicate_offer_id`; (c) `valid_from > valid_until` → `invalid_date_range`, `valid_until` vor Importdatum → `expired_on_import`; (d) gültige Datei mit 3 Zeilen → `valid=True`, `offers` hat 3 Einträge, `write_catalog_version` schreibt Katalog, Versionskopie und Import-Log-Zeile, `catalog_version` stimmt in allen drei überein; (e) Datei mit 2 gültigen und 1 ungültigen Zeile → `valid=False`, `offers == ()`, `write_catalog_version` wirft `ValueError`, Katalogdatei unverändert (SHA-256 vorher = nachher). | `tests/test_catalog_csv_import.py::test_csv_import_rejects_unknown_method`, `::test_csv_import_rejects_duplicate_offer_id_within_file`, `::test_csv_import_rejects_invalid_date_range`, `::test_csv_import_accepts_valid_file_and_writes_catalog_version`, `::test_csv_import_partial_errors_block_entire_import` | 4 |
| AC29 | Konsistenz und Schutz: (a) dieselben drei Angebote als JSON geladen und als CSV importiert ergeben identische `OfferCatalog`-Einträge; (b) `merchant_id` außerhalb des Registers → `unknown_merchant`; (c) `source=partner` ohne `requires_human_review=true` → `partner_requires_human_review`; `source=partner` mit `loss_frame` ohne `partner_method_review` → `partner_method_not_reviewed`; (d) `no_action` in `allowed_methods` → `reserved_method_no_action`; (e) Spalte `deadline_presure` (Tippfehler) → `unknown_column`; (f) `title_internal` mit Prompt-Injection-Muster aus `tests/test_security.py` → `security_flagged`; (g) Datei mit `;`-Trenner und BOM wird korrekt geparst, Listen mit `,` statt `|` in `allowed_methods` → `unknown_method`. | `tests/test_catalog_csv_import.py::test_json_and_csv_share_validator`, `::test_merchant_partner_and_reserved_rules`, `::test_unknown_column_and_security_flag`, `::test_semicolon_bom_and_pipe_lists` | 4 |
| AC30 | Upload-Endpunkt: `POST /catalog/upload` mit gültiger CSV → 200, Antwort enthält `imported` mit allen `offer_id`s und `catalog_version`; `GET /catalog/current` liefert danach dieselbe `catalog_version`; ungültige CSV → 422 mit `errors`, Katalog unverändert; 6 MB → 413; `run_server(host="0.0.0.0")` → `ValueError`. Smoke-Test in `scripts/smoke_test_api.py` ergänzt. | `tests/test_api.py::test_catalog_upload_round_trip_and_limits` | 4 |
| AC32 | Targeting-Modus: `retention` mit gemocktem `GorseClient` → `recommend()` wird 0-mal aufgerufen, Kandidaten stammen aus `own_merchants`, `source == "own_history"`; `discovery` → kein Kandidat mit `merchant_id` in der Kaufhistorie der Person; `mixed` → Reihenfolge erst eigene, dann Gorse, keine Duplikate, Länge ≤ `K_m`. `deploy/gorse/config.toml` enthält `enable_replacement = false`. | `tests/test_candidate_provider.py::test_targeting_modes` | 4, 5 |
| AC33 | Double-Opt-in: (a) Feld fehlt bei 30 von 1 000 Zeilen → 30 Entscheidungen `pending_doi_review` mit `double_opt_in_unverified`, kein Gorse-Sync und keine Manifestzeile für sie, Review-Pack zeigt eine Gruppe mit `subject_count == 30`; (b) `POST /review/doi` mit `yes` → Approval-Datensatz Scope `double_opt_in_confirmation` mit Akteur, Zeitstempel, Grund; Folgelauf behandelt die 30 regulär; `no` → `double_opt_in_denied_by_reviewer`; (c) `False` → `no_action`, `double_opt_in_declined`, `POST /review/doi` für diese Gruppe → 409; (d) Gruppe mit 300 von 1 000 Zeilen → Warnflag `export_error_suspected`; (e) `double_opt_in.field = null` → keine Review-Gruppe, jede Log-Zeile `doi_basis == "upstream_assumed"`. | `tests/test_doi_review.py::test_*` (fünf Tests a–e) | 4 |
| AC34 | Kanal: Person ohne `channels_available` → `no_action`, `no_channel_available`; Person mit `["email"]` bei `config.channels = ["app_push", "email"]` → Manifest `channel == "email"`; Person mit beiden → `"app_push"`. | `tests/test_batch_runner.py::test_channel_blocker_and_priority` | 4 |
| AC35 | Löschung: nach `erase_subject()` liefert der gemockte Gorse-Client `DELETE`-Aufrufe für User und jedes Feedback; `LocalOutcomeStore.load_rows()` enthält die `subject_id` nicht mehr, `summary()["erased_rows"] == n`; `review_pack`, `partner_export`, `attribution`, `offline_learning.load_calibration_dataset` und `outreach_export` liefern die `subject_id` aus einem **älteren** Decision-JSONL nicht mehr; Approval-Scope `subject_erasure` protokolliert. `consent_withdrawn`-Ereignis im Strom löst dieselbe Kette vor dem Sync aus. | `tests/test_subject_erasure.py::test_erasure_propagates_to_all_readers` | 6 |
| AC36 | Exposure-Rückfluss: Lauf 1 (`live`) mit 100 Manifestzeilen erzeugt 100 `offer_received`-Ereignisse (`source_confidence 0.6`); Lauf 2 ohne Rückmeldung: diese Personen haben `recent_nudge_count == 1` und `BatchResult.exposure_feedback_missing == [run_id_1]`; Lauf 2 mit Rückmeldedatei (`delivered`/`clicked`) → Ereignisse mit `0.9` überschreiben die Manifest-Ereignisse, `fatigue_signal.ignored_ratio` nutzt sie; drei Läufe im selben Kalendermonat → vierter Lauf gibt `frequency_cap_exceeded` für alle dreifach kontaktierten. Tupel ohne freigegebene Variante → `no_approved_variant`, keine Manifestzeile, Status `partial`. | `tests/test_outreach_loop.py::test_manifest_events_and_feedback_override`, `::test_contact_cap_enforced_across_runs`, `::test_missing_variant_blocks_export` | 6 |
| AC37 | Shadow/Pause/Anomalie: `mode = live` ohne vorherige Shadow-Läufe → `hold`, `shadow_runs_required:2`; nach zwei Shadow-Läufen derselben `campaign_id` → `live` erlaubt; Shadow-Lauf erzeugt Decision-Log und Review-Pack, aber keine Manifest-Datei; `paused = true` → `hold`, `campaign_paused`, 0 Zeilen; zwei Läufe mit `no_action`-Anteil 0.50 → 0.80 → Flag `no_action_share_delta_exceeded`. | `tests/test_batch_runner.py::test_shadow_pause_and_anomaly_flags` | 4 |
| AC38 | Sensible Kategorien und Partnerfreigabe: Merchant mit Kategorie `apotheke` wird von `build_gorse_items()` und `build_gorse_feedback()` ausgelassen und beim Katalog-Import mit `sensitive_category_merchant` abgelehnt; Kampagne mit `target_category = "apotheke"` → `campaign_config_invalid:sensitive_category`; `source=partner` mit `loss_frame` ohne `governance_policy.partner_method_review[partner_id]` → `partner_method_not_reviewed`, mit Eintrag → gültig, **ohne** Kampagnenkontext prüfbar. | `tests/test_governance_policy.py::test_sensitive_categories_and_partner_review_scope` | 4, 5 |
| AC31 | Betriebshandbuch (Johannes' Kriterium `AC_operator_runbook_exists_and_matches_implementation`): (a) `docs/OPERATOR_RUNBOOK.md` existiert mit exakt den neun Kapitelüberschriften aus Phase 7; (b) `scripts/check_runbook.py` endet mit Exit-Code 0 (alle Pfade, Flags, Config-Schlüssel existieren; Glossar und `list_reason_codes.py` stimmen in beide Richtungen überein); (c) das Kapitel-1-Beispiel wird von `batch_runner.validate_campaign_config()` ohne Fehler akzeptiert und das Kapitel-2-Beispiel von `parse_catalog_csv()` mit `valid=True`; (d) `docs/OPERATOR_RUNBOOK_WALKTHROUGH.md` liegt vor und ist von Johannes datiert. Teile (a) bis (c) laufen als Test, (d) wird in der Fable-Abnahme geprüft. | `tests/test_operator_runbook.py::test_runbook_structure`, `::test_runbook_identifiers_match_implementation`, `::test_runbook_examples_are_valid` | 7 |

---

## 7. Bauplan

Abhängigkeiten: `0 → {1, 2, 3, 3b}` parallel; `4` benötigt `2`, `3` und `3b`;
`5` und `6` benötigen `4` und sind untereinander parallel; `7` zuletzt.

**Harte Gates (aus Abschnitt 8):**

| Gate | Bedingung | Blockiert |
|---|---|---|
| G1 | Johannes hat die Ableitungstabelle 3.5 Zeile für Zeile als fachlich plausibel bestätigt oder korrigiert (schriftlich, als Revision dieses Dokuments). | Phase 3b darf gegen **echte** Daten erst nach G1 laufen; Entwicklung und Tests gegen synthetische Historien sind vorher erlaubt. |
| G2 | Für den 100k-Bestand ist verifiziert, welche der Felder `consent`, `consent_recommender_profiling`, `vulnerability_flag` im CRM existieren und wie `nudge_sent`/`offer_received`-Ereignisse geliefert werden (`fatigue_signal`, `recent_nudge_count` werden daraus abgeleitet, 3.5). Ergebnis als `docs/DATA_FIELD_VERIFICATION_100K.md`. **BLOCKER vor Phase 5 (Q4).** | Phase 5 (Gorse mit echten Daten) |
| G3 | Juristische Bestätigung, dass der vorgelagerte Double-Opt-in (Runde 2 Nr. 14) die Rechtsgrundlage für Profiling und Ansprache abdeckt (Q6). | **Livegang** (Ausspielung an Kunden). Pilot-Sync vorgefilterter echter Daten nach Gorse auf Auftraggeber-Infrastruktur (Nr. 15) ist erlaubt; Entwickler-Laptops sind für echte Daten ausgeschlossen. |
| G4 | Identitäts-Check 4.11 besteht auf einem vollständigen Export (Runde 2 Nr. 9). | Jeder Batch-Lauf auf echten Daten (automatisch erzwungen, kein manueller Schritt). |

### Phase 0: Baseline einfrieren (½ Tag)

- `scripts/decision_snapshot.py`: schreibt die Entscheidungen des 100-Personen-Samples (seed 41) als `tests/fixtures/decisions_100_v2_legacy.json`.
- `tests/test_decision_snapshot.py::test_hundred_person_snapshot_legacy` (wird in Phase 2 durch die v3-Variante ersetzt, nicht gelöscht: beide Snapshots dokumentieren die Änderung).
- DoD: Snapshot existiert; Suite grün.

### Phase 1: Statistik (½ Tag, unabhängig)

- `src/simulation.py`: Anhang A einfügen (`regularized_incomplete_beta`, `student_t_cdf`, `student_t_ppf`, `welch_degrees_of_freedom`); `ab_mean_difference_ci` auf Welch-t; `EffectInterval` um `degrees_of_freedom`, `small_sample_warning` erweitern; `as_uncertainty()` liefert beide mit.
- `src/claim_permissions.py`: **keine** Logikänderung; nur sicherstellen, dass `ci_method == "welch_t"` akzeptiert wird (prüfen, ob irgendwo `"normal_approximation"` hart verglichen wird: `grep -rn normal_approximation src tests`).
- `src/experiment_design.py`: `small_sample_warning` in die Hinweise übernehmen, falls vorhanden.
- Tests: AC12; bestehende `test_adaptation_100_person.py::test_step_2…` bleibt grün (prüft nur Ordnung der Bounds).
- DoD: AC12 grün, Suite grün.

### Phase 2: Decision Model v3 (2–3 Tage)

Reihenfolge innerhalb der Phase (jeder Schritt einzeln committen):

1. `behavioral_methods.py`: `FitSpec`, `FIT_SCORE_SPEC_V2` (2.6), neue `behavioral_fit_score()`-Implementierung, `extra_block_rules`-Auswertung in `evaluate_behavioral_method()`, Zitat-Ergänzungen aus 2.2, `FIT_SCORE_MODEL_VERSION` v2. Alte Tabelle und Regressionstest entfernen; `test_fit_spec_v2_pinned_values` mit Anhang C.
2. `behavioral_heuristics.py`: Änderungen aus 2.3 (`contested_evidence`-Literal ergänzen, zwei Heuristiken nach `REFERENCE_ONLY`, Zitate).
3. `reward.py`: Tabelle 2.4 vollständig; abgeleitete Signale (`progress_made`, `recent_exposure_norm`) in `score_action_reward()` vor `evaluate_behavioral_method()` in den Kontext schreiben; `comparison_type`, `calibration_status`, `baseline_status` in `RewardResult.as_dict()`.
4. `analysis_service.py`, `adaptation.py`, `orchestrator.py`, `agents/statistical.py`: `reward_calibrated` wird aus `config.decision_model.calibration_acknowledged` abgeleitet (eine Hilfsfunktion `reward.calibration_acknowledged(config) -> bool`), nirgends mehr per Default `True`. `adaptation.py:151` setzt es explizit über die Config des Testlaufs.
5. `offline_learning.py`: `current_weights_snapshot()` und `propose_weight_updates()` auf `FIT_SCORE_SPEC_V2.enabler_weights/dampener_weights` umstellen (gleiches Prinzip: adressierbare Einzelgewichte; `MAX_PROPOSAL_STEP` unverändert). `test_full_pipeline_never_touches_live_weights` muss den neuen Snapshot vergleichen.
6. Sensitivitätsharness `scripts/sensitivity_report.py` + `tests/test_sensitivity.py` (Anhang B).
7. Neuer Golden-Snapshot v3 (AC17).
8. Zwei bestehende Tests brauchen unter v2 einen erweiterten Kontext, weil `gain_frame` ohne Enabler jetzt korrekt `blocked` statt `revise` liefert. Die Erwartung bleibt, nur der Kontext ändert sich:
   - `test_reward.py::test_no_action_can_win_against_active_nudge`: Kontext um `"positive_outcome_salience": 0.8` und `"target_behavior_type": "prevention"` ergänzen. Nachgerechnet: `fit_v2 = 0.8 · (1 − 0.72) = 0.224`; `action_fit ≈ 0.44`; `risk ≈ 0.2325`; `reward ≈ 0.236` < `no_action_utility 0.404` → weiterhin `no_action_wins`.
   - `test_reward.py::test_policy_decision_selects_cognitive_ease_for_high_friction_when_allowed`: bleibt ohne Kontextänderung grün (Tie-Break nach Registry-Reihenfolge, siehe 2.6); zusätzlich `assertEqual` auf `decision["ranking"][1]["evaluated_action"] == "simplification"` ergänzen, damit der Tie dokumentiert ist.
   - `adaptation.py::generate_100_person_adaptation_sample()` muss `target_behavior_type="adoption"` und pro Zeile `positive_outcome_salience` (deterministisch aus dem Seed) setzen, sonst verschwindet `gain_frame` vollständig aus dem Sample und `NUDGE_METHODS`-Abdeckung sinkt.
- Tests: AC8, AC9, AC10, AC11, AC15, AC17; alle bestehenden `test_reward.py`, `test_behavioral_methods.py`, `test_behavioral_heuristics.py`, `test_adaptation_100_person.py`, `test_offline_learning.py` angepasst und grün.
- DoD: alles grün; `docs/SENSITIVITY_REPORT_decision_model_v3.md` liegt vor; `docs/FORMULA_AUDIT_FABLE_BRIEFING.md` erhält Revision 4 mit Verweis auf dieses Dokument.

### Phase 3: Skalierung (1–2 Tage, parallel zu 2)

- `analysis_service.py`: `REPORT_ROW_LIMIT`, `policy_rows_processed`, `policy_rows_truncated`.
- `src/batch_runner.py`, `scripts/run_batch.py`, `NullCandidateProvider` (Minimalform, ohne `src/recommender/gorse_*`).
- Tests: AC13 (2 000 Zeilen standardmäßig; 100 000 hinter Env-Flag).
- DoD: AC13 grün; bestehende `test_analysis_service.py` grün.

### Phase 3b: Signal-Builder (2 Tage, parallel zu 2 und 3, nach 0)

- `src/signal_builder.py` nach 3.5 (Config, `build_signal_vector`, `build_peer_stats`, `SignalVector.as_row()`), Reuse von `input_adapters.adapt_rows()` und `behavioral_math.temporal_decay()`.
- `data_contracts.evaluate_transaction_data_contract()`.
- `pii_vault.verify_identity_stability()` (4.11) und `config.identity_field` als Pflichtfeld.
- Anlieferung (Runde 2 Nr. 11): Datei-/JSON-Export über die bestehenden Adapter (`adapt_csv_file`, `adapt_json_payload`). Ein Datenbank-Adapter wird **nur** gebaut, wenn die Prüfung des Anlieferungsformats das verlangt; dann als `input_adapters.adapt_sql_rows(cursor, config)` mit identischer `SourceConfig`, ohne eigene Logik.
- `scripts/generate_transaction_sample.py`: synthetische Historien für 1 000 Subjekte (seed-basiert) mit den sieben Ereignistypen aus 3.5; dient AC19 und später AC13. Der Generator erzeugt auch den Startzustand "keine früheren Ausspielungen" (Runde 2 Nr. 10: alle Personen Fatigue 0, keine Klick-Historie), der als akzeptierter Anfangszustand gilt.
- `tests/fixtures/signal_builder_pins.json` mit drei handgerechneten Historien (das Implementierungsmodell rechnet die Pins nach der Tabelle 3.5 aus und dokumentiert die Rechnung im Fixture-Kommentarfeld `derivation_notes`).
- Tests: AC19 (a–g), AC24 (a–d).
- DoD: AC19 und AC24 grün; Ableitungstabelle 3.5 als `docs/SIGNAL_DERIVATION_V1.md` extrahiert und Johannes zur G1-Prüfung vorgelegt.

### Phase 4: Katalog, Per-Subject-Vertrag, Holdout, Kampagnen-Config (2–3 Tage, nach 2, 3 und 3b)

- `config/merchants.json` (Schema 3.3) und `src/offer_catalog.py` (Laden, Validieren inkl. `merchant_id`/`source`/Partner-Regeln, `allowed_methods()`, `signals()`, `is_contraindicated()`, `is_expired()`, `active_offers_for_merchant()`), `config/offer_catalog.example.json` mit Kino-Beispiel plus zwei Restaurant-Beispielen (eines `source: "partner"`).
- `reward.decide_for_subject()` (4.3 inkl. `merchant_signals`-Merge), `RecordedCandidateProvider` (liefert Merchants, expandiert über Katalog), Fixtures `tests/fixtures/gorse_candidates_small.json`.
- `src/holdout.py` (4.8), `batch_runner.validate_campaign_config()` (4.9), `governance.manipulation_review_approved_methods`-Mechanik.
- `src/governance_policy.py` und `config/governance_policy.json` (4.10); `reward_policy_blockers()` liest `contact_cap`, `fatigue_hold_threshold`, `vulnerability.unknown_policy` aus `context["governance_policy"]` (Signatur unverändert, Defaults identisch mit heute).
- Kanal-Blocker `no_channel_available`, `reachable_channels`, Review-Pack (4.5, 4.9).
- Neu in 1.3: `targeting_mode` mit `own_merchants` aus dem Signal-Builder (4.1, 3.5), `natural_progress_prior`-Kaskade (3.5), `deadline_pressure`-Ableitung (4.3), Double-Opt-in-Review inkl. `GET/POST /review/doi` (4.13), Shadow-Modus, `paused`, Anomalie-Flags (4.16), `sensitive_categories` in Katalog-Validierung und Kampagnen-Validierung (4.1, 4.10), `partner_method_review` im Policy-Scope (4.10, 4.12), `DecisionConstants` in `reward.py` (Anhang B).
- Katalog-CSV-Import (4.12): `offer_catalog.validate_offer()` als gemeinsamer Validator, `src/catalog_csv_import.py`, Upload-Endpunkte in `src/api.py`, `config/offer_catalog.example.csv` (dieselben drei Angebote wie die JSON-Beispieldatei). Reihenfolge innerhalb der Phase: zuerst `offer_catalog.py` mit `validate_offer()`, dann JSON-Loader darauf umstellen, dann CSV-Import, zuletzt Endpunkte.
- `_policy_decisions()` auf `decide_for_subject()`; Reporting liest `selected_offer_id` und `merchant_id` zusätzlich (Spalten im Markdown-Policy-Summary).
- `PRODUCT_VISION_V2.md`: Glossar-Absatz (3.2).
- Tests: AC1, AC4, AC5, AC6, AC14, AC21, AC22, AC23, AC26, AC27, AC28, AC29, AC30, AC32 (Retention/Mixed-Teil mit gemocktem Client), AC33, AC34, AC37, AC38.
- DoD: alles grün; Legacy-Pfad (`candidate_mode == "legacy_global"`) deckt alle bestehenden Tests unverändert ab; Batch läuft Ende-zu-Ende mit synthetischen Historien (3b) → Identitäts-Check → Signal-Builder → Recorded-Kandidaten → Entscheidungen → Review-Pack.

### Phase 5: Gorse-Adapter (2–3 Tage, nach 4)

- **Voraussetzung: Gate G2 erfüllt.** Bis G3 nur synthetische Daten (3b-Generator) nach Gorse.
- `src/recommender/gorse_client.py`, `gorse_sync.py` (Users aus Signal-Builder-Rows, Items aus `merchants.json`, `purchase`-Feedback aus der Ereignis-Historie), `candidate_provider.py::GorseCandidateProvider` mit Merchant→Offer-Expansion (4.1).
- `deploy/gorse/docker-compose.yml` (`gorse-in-one` + Postgres + Redis, ENTSCHIEDEN Q9) und `deploy/gorse/config.toml` mit den Feedback-Typen aus 4.1 und `api_key` aus Env. Betrieb in der **Infrastruktur des Auftraggebers** (Runde 2 Nr. 15): `base_url` über `https://` mit Zertifikat des Auftraggebers; `GORSE_API_KEY` und `vault_secret` aus dessen Secret-Store; Compose-Volumes auf verschlüsseltem Speicher. `docs/RECOMMENDER_OPERATIONS.md` dokumentiert diese Anforderungen als Checkliste für das Infrastrukturteam.
- `docs/RECOMMENDER_OPERATIONS.md`: Start, Sync, Re-Sync bei Key-Rotation, Health, Verfahren zum Nachladen des Angebotskatalogs ohne Neutraining.
- Neu in 1.3: `enable_replacement = false` und `positive_feedback_ttl` explizit in `config.toml`; Ausschluss sensibler Kategorien in `build_gorse_items()`/`build_gorse_feedback()`; `DELETE`-Aufrufe für 4.14; `sync_completed_at` vor `attach()`.
- Tests: AC2, AC3, AC7, AC18 (geskippt ohne Service), AC32 (Discovery-Teil gegen Mock), AC38 (Sync-Teil).
- DoD: Mock-Tests grün; AC18 einmal manuell gegen Docker-Gorse mit synthetischen Historien grün und im PR-Text protokolliert.

### Phase 6: Decision-Log, Outcome-Rückfluss, Partner-Export (1–2 Tage, nach 4, parallel zu 5)

- `batch_runner`: `DecisionLogRow` je Entscheidung in `LocalOutcomeStore`; Erweiterungen aus 4.6 (`offer_id`, `merchant_id`, Outcome-Keys `redeemed`/`clicked`/`impression`).
- `gorse_sync.build_gorse_feedback()` aus Outcome-Events; Voucher-Code-Auflösung `(voucher_code, redeemed_at) → offer_redeemed`.
- `src/partner_export.py` (4.7) inkl. Voucher-Code-Erzeugung und Vault-Ablage (nur für `redemption_mode == "partner_code"`).
- `src/attribution.py` (4.6): Attributionsfenster, last-touch, `pending`.
- Neu in 1.3: `src/subject_erasure.py` und `scripts/erase_subject.py` (4.14), Ereignistyp `consent_withdrawn` im Signal-Builder; Outreach-Manifest, `approved_variants.json`-Leser, Manifest-Ereignisse und Rückmelde-Import (4.15); Retention aus Policy; Gorse `positive_feedback_ttl` aus `retention.gorse_feedback_days` in `deploy/gorse/config.toml` (Phase 5 übernimmt den Wert).
- Tests: AC16, AC20, AC25, AC35, AC36.

### Phase 7: Fable-Abnahme und Betriebshandbuch

- Input für Fable: Diff aller Phasen, Sensitivitätsreport, AC18-Protokoll, G1-Revision von 3.5, `DATA_FIELD_VERIFICATION_100K.md`, Status von G3, und das Betriebshandbuch (unten).
- Die Abnahme selbst ist nicht Teil der Implementierungsarbeit.

**Betriebshandbuch `docs/OPERATOR_RUNBOOK.md` (Ergänzung von Johannes, 2026-10-11):**

Geschrieben vom Implementierungsmodell **nach** Abschluss der Phasen 0 bis 6,
parallel zur Fable-Abnahme. Es beschreibt das **tatsächlich gebaute System**,
nicht diese Spezifikation; Spezifikationssprache darf nicht kopiert werden.
Zielgruppe: Johannes als Betreiber, ohne Code-Lektüre. Sprache Deutsch.
Pflichtkapitel in dieser Reihenfolge, Überschriften exakt so:

1. `## 1. Kampagne anlegen`: alle Pflichtfelder der Kampagnen-Config (4.9) mit einem vollständigen, lauffähigen Beispiel; Hinweis, dass `target_behavior_type` pro Kampagne gesetzt werden muss und was ohne ihn passiert.
2. `## 2. Angebotskatalog pflegen`: Schritt-für-Schritt-Anleitung für den CSV-Upload (4.12) mit `config/offer_catalog.example.csv`, Erklärung jeder Pflichtspalte, Verhalten bei Validierungsfehlern (keine Teilübernahme), Rollback über `vault/catalog/versions/`.
3. `## 3. Lauf starten und Ergebnis lesen`: exakter Aufruf von `scripts/run_batch.py` mit allen Flags, Speicherorte von JSONL-Ausgabe, Review-Pack und Decision-Log, Erklärung der Felder einer `SubjectDecision` und des `BatchResult`-Status (`completed`, `partial`, `aborted`, `hold`).
4. `## 4. Freigabe-Workflow`: was das Review-Pack zeigt (Zusammenfassung + 25 geschichtete Stichproben), eine Prüfliste mit mindestens diesen Punkten: Anteil `no_action` plausibel, keine Methode aus `HUMAN_REVIEW_METHODS` ohne Review-Eintrag, `governance_policy_version` und `catalog_version` wie erwartet, Stichprobe auf offensichtlich unpassende Angebot-Methode-Kombinationen gelesen; dann der `approval`-Aufruf mit `run_id`.
5. `## 5. Diagnose von Massen-no_action`: Tabelle "Reason-Code → fehlendes Feld oder Gate → Behebung" für mindestens `vulnerability_unknown`, `missing_consent`, `frequency_cap_exceeded`, `high_fatigue`, `calibration_not_acknowledged`, `no_offer_candidates`, `control_group`, `campaign_config_incomplete:*`, `identity_unstable:*`, `recommender_unavailable`; dazu der konkrete Befehl, mit dem die `no_action_reasons`-Verteilung aus dem `BatchResult` gelesen wird.
6. `## 6. Fehlerbild-Glossar`: **alle** Reason-Codes, die im Code als String-Literal vorkommen und in `SubjectDecision.reason_codes`, `BatchResult`, `CsvRowError.reason` oder `SecurityReview.risk_type` erscheinen können, mit Klartext-Erklärung und empfohlener Reaktion. Das Glossar wird nicht aus dem Gedächtnis geschrieben, sondern aus der Ausgabe von `scripts/list_reason_codes.py` (neu, siehe unten) erzeugt und dann erklärt. Beispiel für die nötige Genauigkeit: der Code kennt `treatment_control_contamination`, nicht `contaminated`.
7. `## 7. Grenzen und bewusste Annahmen`: Liste aller `[EXPERT_PRIOR]`-Platzhalter mit aktuellem Wert, Fundstelle (Datei und Konstante) und der Regel, wann sie geändert werden dürfen (nur über Governance-Policy oder den Offline-Learning-Pfad, nie per Hand im Code); explizit `recent_window_days`, `half_life_days`, `peer_group_min_size`, `no_action_margin`, `contact_cap`, `attribution_window_days`, `holdout_ratio`, `natural_progress_prior`, `min_shadow_runs`; dazu der Hinweis, dass Discovery-Empfehlungen bis zum nächsten Gorse-Trainingszyklus veraltet sein können (4.1) und dass die ersten Läufe einen hohen `no_action`-Anteil haben werden (synthetisch 56 %), solange Exposure-Historie und Katalog dünn sind.
8. `## 8. Double-Opt-in-Review`: Bedienung von `GET /review/doi`, die drei Zustände aus 4.13 mit ihren vier Reason-Codes (`double_opt_in_unverified`, `double_opt_in_declined`, `double_opt_in_denied_by_reviewer`, Historie-Eintrag nach `yes`), was eine Gruppe ist, warum "Yes für alles" nicht vorgesehen ist, und wo die Protokolle liegen.
9. `## 9. Löschung und Widerruf`: Aufruf von `scripts/erase_subject.py`, was in Gorse, Outcome-Store und Decision-Historie passiert, wie `consent_withdrawn` im Ereignisstrom wirkt, Retention-Fristen aus der Policy, und wie Shadow-Modus und `paused` benutzt werden (4.16).

**Mechanische Prüfung `[STRUKTUR]`:** Zwei neue Hilfsmittel, damit "gegen die
Implementierung nachvollzogen" nicht nur behauptet wird:

- `scripts/list_reason_codes.py`: durchsucht `src/` nach String-Literalen, die als Reason-Code verwendet werden (Zuweisungen an `reason_codes`, `blockers.append(...)`, `reason=`, `risk_type=`, `blocked_reason=`, `CsvRowError(... reason=...)`, Präfix-Codes mit `:`), und gibt die sortierte Menge als JSON aus. Wird auch von Test AC31 benutzt.
- `scripts/check_runbook.py`: liest `docs/OPERATOR_RUNBOOK.md`, extrahiert alle Backtick-Bezeichner und prüft: Dateipfade existieren; CLI-Flags werden vom `argparse`-Parser des genannten Skripts akzeptiert; Config-Schlüssel kommen in `config/*.json` oder den Validatoren vor; jeder im Glossar genannte Reason-Code ist in der Ausgabe von `list_reason_codes.py` enthalten **und** jeder Code aus dieser Ausgabe ist im Glossar erklärt (beide Richtungen); die neun Kapitelüberschriften sind exakt vorhanden. Exit-Code ≠ 0 bei jeder Abweichung, mit Liste.

Zusätzlich führt Johannes die Kapitel 1 bis 4 einmal **selbst** auf synthetischen
Daten durch und protokolliert das in `docs/OPERATOR_RUNBOOK_WALKTHROUGH.md`
(Datum, verwendete Beispieldateien, Abweichungen). Erst danach gilt AC31 als
erfüllt; der Walkthrough ist Input für die Fable-Abnahme.

---

## 8. Fragen an Johannes: Antworten und Status (final, 2026-10-10)

Status-Tags: **ENTSCHIEDEN** (gilt als Fakt), **BEWUSST OFFEN** (vertagt, Architektur
muss es offen halten), **BLOCKER** (hartes Gate, siehe Bauplan).

| # | Frage (Kurzform) | Status | Antwort und Konsequenz in dieser Spezifikation |
|---|---|---|---|
| Q1 | Datenvolumen/-form pro Kunde | **ENTSCHIEDEN** | Echte Rohereignis-Historie (Location, Ort, Zeitpunkt, Häufigkeit, Ausgabehöhe, Einzahlungen, Einzahlung→Ausgabe-Latenz, Präferenzen), mehrere Zeilen pro Kunde. → Neuer Signal-Builder 3.5, Phase 3b, Gate G1. Demografie ggf. später, nicht in v1. |
| Q2 | Angebotskatalog strukturiert? | **BEWUSST OFFEN** | Wird jetzt nicht befüllt. → Gorse-Items sind Merchants (4.1), Katalog wird pro Lauf geladen, leerer Katalog ist gültig (3.3). Phase 4/5 laufen mit Beispielkatalog. Befüllung ist Datenvorgang ohne Codeänderung. |
| Q3 | Framing pro Person? | **ENTSCHIEDEN** | Mechanismus pro Person, Content pro `(offer, method, segment)`, menschlich freigegeben (3.4). |
| Q4 | CRM-Felder im 100k-Bestand | **BLOCKER vor Phase 5** | Nicht verifiziert. → Gate G2. `fatigue_signal` und `recent_nudge_count` werden aus Exposure-Ereignissen abgeleitet (3.5), müssen also nicht als Felder existieren; `consent`, `consent_recommender_profiling`, `vulnerability_flag` müssen. |
| Q5 | Interaktionshistorie für Gorse | **ENTSCHIEDEN** | Echte Besuchs-/Ausgabenhistorie pro Kunde und Location. → `purchase`-Feedback auf Merchant-Items; Gorse ab Tag 1 personalisiert. |
| Q6 | Rechtsgrundlage Profiling | **BLOCKER vor Livegang** | Juristische Prüfung läuft; nichts wird angenommen. → Gate G3; `consent_recommender_profiling`-Gate bleibt hart (4.2 Nr. 5). |
| Q7 | Gemessene Baseline | **ENTSCHIEDEN** | Keine. → `baseline_status = "unmeasured"`, Cold Start (2.4). |
| Q8 | Holdout | **ENTSCHIEDEN** | 10 % über `experiment_group`. → 4.8, AC21. |
| Q9 | Gorse-Hosting | **ENTSCHIEDEN** | Docker-Compose lokal für Pilot. → Phase 5. |
| Q10 | Outcome-Metrik | **ENTSCHIEDEN** | `redeemed` primär, `clicked` sekundär. → 4.1, 4.6. |
| Q11 | `target_behavior_type` | **ENTSCHIEDEN (Prozessregel)** | Pro Kampagne explizit, kein globaler Default; ohne Wert bleibt `gain_frame` blockiert. → 4.9, AC22. |
| Q12 | Kanonische Repo-Kopie | **ENTSCHIEDEN** | `Behavioral Recommender Engine/`, Sync nach jeder Phase. → §0 Nr. 5. |

**Zusatz aus dem Geschäftskontext:** Partner erhalten nie `subject_id` oder
re-identifizierbare Daten. → Abschnitt 4.7, R18, AC20.

**Follow-up-Liste (nicht jetzt blockierend, vor der jeweiligen Phase zu erledigen):**

1. Angebotskatalog mit echten Partner-Angeboten befüllen (Q2): vor dem ersten Lauf, der Ansprachen erzeugen soll; Phase 4/5 selbst sind nicht blockiert.
2. Datenfelder aus Q4 gegen den realen 100k-Bestand verifizieren (G2): vor Phase 5.
3. Rechtsgrundlage für Profiling klären (G3): vor jedem Sync echter Daten und vor Livegang.
4. `target_behavior_type` pro tatsächlicher Kampagne setzen: laufend, durch 4.9 erzwungen.
5. Ableitungstabelle 3.5 fachlich prüfen (G1): vor dem ersten Signal-Builder-Lauf auf echten Daten.

### Runde 2 (2026-10-11): 20 Rückfragen von Fable, Antworten und Konsequenz

| # | Thema | Status | Konsequenz in dieser Spezifikation |
|---|---|---|---|
| 1 | Produkt / Endkunde | **ENTSCHIEDEN (mit Auflage)** | Konsumenten-Wallet, direkte Plattform-Kommunikation. Auflage Konfigurierbarkeit → §0 Nr. 7, Governance-Policy 4.10, R22, AC26. |
| 2 | Lauf pro Kategorie | **ENTSCHIEDEN** | Bestätigt; 3.5 bleibt auf `target_category` pro Lauf. |
| 3 | Ein Angebot pro Kunde und Lauf | **ENTSCHIEDEN** | Bestätigt; 4.3 Schritt 4. |
| 4 | Kontingente/Budgets | **ENTSCHIEDEN: keine** | R1 bleibt strikt; kein Allokationsschritt (3.3). |
| 5 | Einlöseweg | **ENTSCHIEDEN: beide** | `redemption_mode` im Katalog (3.3), 4.7 Nr. 3 nur für `partner_code`. |
| 6 | Partner-Exklusivität | **ENTSCHIEDEN: keine** | Reward entscheidet (3.3). |
| 7 | Einzelereignisse | **ENTSCHIEDEN** | Signal-Builder 3.5 bleibt ereignisbasiert. |
| 8 | Historientiefe/Volumen | **OFFEN** | 90-Tage-Fenster und 30-Tage-Halbwertszeit bleiben Platzhalter, werden **nicht** an reale Verteilung angepasst (3.5 Config-Kommentare). Follow-up 6. |
| 9 | Stabile Kunden-ID | **OFFEN** | Identitäts-Check 4.11, Gate G4, R23, AC24: fehlschlagen und melden, nie stillschweigend. |
| 10 | Frühere Ausspielungen geloggt | **OFFEN, Fallback akzeptiert** | Startzustand Fatigue 0 / keine Klick-Historie ist gültig (Phase 3b Generator). |
| 11 | Anlieferungsformat | **OFFEN** | Datei/JSON über bestehende Adapter; DB-Adapter nur bei Bedarf in 3b. |
| 12 | Anzahl Merchants/Kategorien | **OFFEN** | Arbeitsannahme 10–50 Kategorien; `peer_group_min_size = 50` bleibt. Follow-up 7. |
| 13 | Vulnerabilitäts-Feld | **OFFEN, mit Fallback** | `unknown_policy = "no_action"` als Policy-Default (4.10). |
| 14 | Rechtsgrundlage, Form | **ENTSCHIEDEN** | Opt-in-Gate angelegt, per Policy deaktiviert (`profiling_gate_enabled: false`); Double-Opt-in vorgelagert. 4.2 Nr. 5, G3 präzisiert. |
| 15 | Pilot-Infrastruktur | **ENTSCHIEDEN** | Auftraggeber-Infrastruktur; Phase 5 Betriebsanforderungen. |
| 16 | Attributionsfenster | **ENTSCHIEDEN (Startwert)** | 14 Tage oder `valid_until`, last-touch, `pending` (4.6, R24, AC25). |
| 17 | Kadenz / Kontaktgrenze | **ENTSCHIEDEN (Startwert)** | Wöchentlich; 3 Kontakte pro Kalendermonat (3.5, 4.10 `contact_cap`). |
| 18 | Kanäle / Sprache / Marke | **ENTSCHIEDEN** | Plattform-Marke, Deutsch, `app_push` + `email` (4.9). |
| 19 | Freigabe | **TEILWEISE OFFEN** | Review-Pack 25 geschichtete Zeilen, Freigabe pro Kampagne (4.5, R25, AC27); `approver_role` Platzhalter. Follow-up 8. |
| 20 | Ausgabehöhe | **ENTSCHIEDEN: nein** | Bleibt überall ausgeschlossen (4.1, 3.5). |

**Follow-up-Liste, ergänzt (Runde 2):**

6. Historientiefe, Ereignisse pro Kunde und aktive Kunden in 90 Tagen nachliefern (Nr. 8): vor der ersten Sensitivitätsauswertung auf echten Daten; Platzhalter bleiben bis dahin unverändert.
7. Anzahl Merchants und Kategorien nachliefern (Nr. 12): vor Phase 5, damit `peer_group_min_size` und Gorse-`category`-Filter geprüft werden können.
8. Rolle und Name des Freigebers beim Auftraggeber (Nr. 19): vor dem ersten Review-Pack auf echten Daten; bis dahin `approver_role = "campaign_owner"`.
9. Anlieferungsformat bestätigen (Nr. 11): vor Phase 3b-Abschluss.

### Runde 3 (2026-10-11): Strategische Gesamtprüfung durch Fable, Befunde und Status

| # | Befund | Schwere | Behoben in |
|---|---|---|---|
| S1 | Gorse mit `purchase`-Feedback und Standard-Replacement empfiehlt nur nie besuchte Merchants; Retention-Kampagnen (Kino-Beispiel) wären unmöglich. | strategisch, kritisch | 4.1 `targeting_mode`, 3.5 `own_merchants`, R28, AC32 |
| S2 | `expected_natural_progress = progress_made` machte Stammkunden strukturell unansprechbar. | strategisch, kritisch | 3.5 Kaskade, `natural_progress_prior`, R-Anhang B |
| S3 | Fehlender Kanal nullte nur den Fit; Person blieb wählbar, Export wäre fehlgeschlagen. | Nahtstelle Framing→Outreach | 4.9 Blocker `no_channel_available`, AC34 |
| S4 | `partner_method_review` im Kampagnen-Scope war beim Katalog-Import (ohne Kampagne) nicht prüfbar; Konfigurierbarkeits-Auflage ließ offen, welche Konstanten Sicherheitsboden sind; mehrere `reward.py`-Konstanten fehlten im Sensitivitätstest. | Konsistenz | 4.10, 4.12, Anhang B, `DecisionConstants` |
| S5 | Aktivierungs-Mechanismen (`goal_setting`, `commitment`, …) haben im Gutschein-Kontext keinen klaren Auslöser. | strategisch, mittel | 4.9 Beispiel-Default ohne diese Methoden; Registry unverändert |
| S6 | Kaufverhalten in sensiblen Kategorien als Trainingssignal/Zielgruppe (Art. 9 DSGVO-Risiko); kein Löschkonzept/Widerrufs-Propagation. | rechtlich, kritisch | 4.1, 4.10 `sensitive_categories`, 4.14, R31, R34, AC35, AC38 |
| S7 | `deadline_pressure` statisch aus dem Katalog, obwohl der Mechanismus zeitabhängig ist. | fachlich, klein | 4.3 Ableitung aus `valid_until` |
| S8 | Content→Outreach undefiniert (Segment, Variante, Kanalwahl) und kein Exposure-Rückfluss: Kontaktgrenze hätte nie gegriffen. | Nahtstelle, kritisch | 4.15, R32, AC36 |
| S9 | Kein Shadow-Modus, kein Not-Aus, keine Drift-Sichtbarkeit vor einem 100k-Piloten. | operativ | 4.16, R33, AC37 |
| S10 | Double-Opt-in-Annahme ungeprüft (Vorgabe Johannes). | Nahtstelle PII→Recommender | 4.13, R29, AC33 |
| S11 | §0 Nr. 4 verbot Änderungen an `pii_vault.py`/`approval.py`, die 4.10/4.11 brauchen; verwies auf nicht existierendes "2.9"; Orphan-Tabellenzeilen in 4.1. | Konsistenz, redaktionell | §0, 4.1 |

**Follow-up-Liste, ergänzt (Runde 3):**

10. `sensitive_categories` fachlich und juristisch festlegen (Default-Liste in 4.10 ist ein Vorschlag von Fable, keine Rechtsberatung): vor Phase 5.
11. Rückmeldeschnittstelle des Ausspielsystems (4.15 Stufe 2) mit dem Auftraggeber vereinbaren: vor dem ersten `live`-Lauf; bis dahin gilt Stufe 1 (geplant = kontaktiert).
12. `targeting_mode` pro Kampagne festlegen (Retention vs. Discovery ist eine Geschäftsentscheidung je Partner): laufend, durch 4.9 erzwungen.

---

## Anhang A: Welch-t-Referenzimplementierung (stdlib, verifiziert)

Verifiziert am 2026-10-10 gegen Tabellenwerte: `t(0.975; df)` für df = 1, 2, 5,
10, 18, 30, 100 → 12.706, 4.303, 2.571, 2.228, 2.101, 2.042, 1.984 (alle
innerhalb 0.002); `t(0.95; 10) = 1.812`; `t(0.995; 10) = 3.169`.
Welch-df: gleiche Varianz und n=10/10 → 18.0; Varianz 4 vs 1, n 10 vs 20 → 11.307.

```python
import math

def _betacf(a: float, b: float, x: float, *, max_iter: int = 300, eps: float = 3e-14) -> float:
    """Continued fraction for the regularized incomplete beta (Numerical Recipes, betacf)."""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    d = 1.0 / d if abs(d) > 1e-300 else 1e300
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / d if abs(d) > 1e-300 else 1e300
        c = 1.0 + aa / c if abs(c) > 1e-300 else 1e300
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / d if abs(d) > 1e-300 else 1e300
        c = 1.0 + aa / c if abs(c) > 1e-300 else 1e300
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h

def regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_front = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                + a * math.log(x) + b * math.log(1.0 - x))
    front = math.exp(ln_front)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b

def student_t_cdf(t: float, df: float) -> float:
    x = df / (df + t * t)
    tail = 0.5 * regularized_incomplete_beta(df / 2.0, 0.5, x)
    return 1.0 - tail if t >= 0 else tail

def student_t_ppf(p: float, df: float) -> float:
    """Inverse CDF by bisection; p in (0, 1), df > 0."""
    if not 0.0 < p < 1.0 or df <= 0:
        raise ValueError("p must be in (0, 1) and df positive.")
    if p < 0.5:
        return -student_t_ppf(1.0 - p, df)
    lo, hi = 0.0, 1.0
    while student_t_cdf(hi, df) < p:
        hi *= 2.0
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if student_t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)

def welch_degrees_of_freedom(var_t: float, n_t: int, var_c: float, n_c: int) -> float:
    a, b = var_t / n_t, var_c / n_c
    denominator = (a * a) / (n_t - 1) + (b * b) / (n_c - 1)
    if denominator == 0.0:
        return float(n_t + n_c - 2)   # beide Varianzen 0: degenerierter Fall, konservativ
    return (a + b) ** 2 / denominator
```

`ab_mean_difference_ci` wird zu:

```python
if len(treatment) < 2 or len(control) < 2:
    raise ValueError("Each arm needs at least two observations for a variance estimate.")
var_t, var_c = sample_variance(treatment), sample_variance(control)
se = math.sqrt(var_t / len(treatment) + var_c / len(control))
df = welch_degrees_of_freedom(var_t, len(treatment), var_c, len(control))
t_value = student_t_ppf(1.0 - alpha / 2.0, df)
margin = t_value * se
return EffectInterval(..., ci_method="welch_t", degrees_of_freedom=round(df, 3),
                      small_sample_warning=min(len(treatment), len(control)) < 30)
```

## Anhang B: Sensitivitätstest (Spec §13, "reasonable parameter perturbations")

- Datensatz: 100-Personen-Sample (seed 41) **plus** 400 Personen aus einem zweiten Generator-Seed (`seed=42`), um nicht gegen genau die Fälle zu testen, an denen Gewichte früher abgestimmt wurden.
- Kandidatenmodus: `legacy_global` (voller Methodensatz), damit alle Methoden getestet werden.
- Störungen, jeweils einzeln, ±25 % (Clip in [0, 1]; Gewichte, die auf 1.0 normiert sind, werden nach der Störung renormiert): jede Komponente von `ActionFitWeights`, `RiskWeights`, `DecisionWeights.{risk_penalty, burden_cost, uncertainty_penalty, no_action_margin}`, jede `enabler_weight`/`dampener_weight` in `FIT_SCORE_SPEC_V2`, **und (ergänzt in 1.3, Befund S4c) die bisher unversionierten Konstanten in `reward.py`**: `_MANIPULATION_RISK_VALUE` (0.15/0.5/0.85), `autonomy_risk` (0.6/0.15), `social_pressure_risk` (0.6), die Inkremente in `_historical_response_fit` (+0.3/+0.3/−0.1), `_journey_fit` (1.0/0.3/0.5), der Neutralwert 0.5 in `_current_state_fit_and_contradiction`, der Heuristik-Schwellwert 0.65, `natural_progress_prior` (0.42), die `deadline_pressure`-Ableitung (30 Tage). Diese Konstanten werden in Phase 2 in ein `DecisionConstants`-Dataclass gehoben (gleiche Werte, nur adressierbar), damit der Harness sie stören kann.
- Metrik pro Störung: Anteil Personen, deren `selected_action` sich ändert (Top-1-Flip-Rate) und deren `selected_offer_id` sich ändert (im Per-Subject-Modus, Phase 4).
- Akzeptanz: AC15. Zusätzlich wird für jeden Flip `|reward_vorher − reward_nachher|` protokolliert; Flips mit Differenz > `2 · no_action_margin` werden im Report einzeln gelistet und müssen von Johannes bewertet werden.
- Output: `docs/SENSITIVITY_REPORT_<DECISION_MODEL_VERSION>.md` mit Tabelle Parameter × Flip-Rate und Liste der größten Flips.

## Anhang C: Pin-Werte für `test_fit_spec_v2_pinned_values`

Berechnet aus 2.1/2.6 mit Gewichten 1.0; Kontext = nur die genannten Signale.
Das Implementierungsmodell muss diese Werte exakt (±1e-9 nach `round(…, 4)`)
reproduzieren.

| Methode | Kontext | erwarteter `fit_score` |
|---|---|---|
| `cognitive_ease` | friction 0.95 | 0.95 |
| `cognitive_ease` | friction 0.95, attention 0.45 | 0.70 |
| `simplification` | friction 0.8 | 0.80 |
| `simplification` | friction 0.8, option_count 12 (→ `_scale` 1.0) | 0.90 |
| `gain_frame` | positive_outcome_salience 0.8, fatigue 0.25, target_behavior_type "prevention" | 0.60 |
| `gain_frame` | positive_outcome_salience 0.8, target_behavior_type "detection" | blocked (`target_behavior_type_not_allowed`) |
| `loss_frame` | truthful_loss True, deadline 0.6, loss_salience 0.4, fatigue 0.2 | 0.40 |
| `loss_frame` | truthful_loss False, deadline 0.9 | blocked (`missing_signal:truthful_loss`) |
| `progress_feedback` | activation_gap 0.2, resistance 0.1 | 0.72 |
| `progress_feedback` | activation_gap 0.9 | blocked (`no_progress_to_report`) |
| `timely_reminder` | trigger True, deadline 0.8, fatigue 0.2, recent_nudge_count 1, frequency_cap 4 | 0.80 · (1 − mean(0.2, 0.25)) = 0.62 |
| `social_proof` | peer_reference_group_valid True, subject_below_norm True, peer_norm 0.9, resistance 0.3 | 0.63 |
| `social_proof` | peer_reference_group_valid True, subject_below_norm False, peer_norm 0.9 | blocked (`norm_boomerang_risk`) |
| `reciprocity` | unconditional_benefit_given True, trust_gap 0.5 | 0.75 |
| `default` | default_available True, switching_cost 0.6 | 0.60 |
| `default` | default_available True, friction 0.4, switching_cost 0.6 | 0.50 |
| jede Methode | kein Enabler vorhanden | blocked (`missing_signal:*`) |

Rechenregel zur Kontrolle: `fit = mean(verfügbare Enabler) · (1 − mean(Dampener))`,
fehlende Dampener zählen als 0, Mittelwert der Dampener über die *definierten*
Dampener der Methode. Beispiel `timely_reminder`: Dampener sind `fatigue_signal`
(0.2) und `recent_exposure_norm` (1/4 = 0.25) → mean 0.225 → 0.8 · 0.775 = 0.62.

## Anhang D: Geänderte und neue Dateien (Übersicht)

| Datei | Phase | Art |
|---|---|---|
| `src/simulation.py` | 1 | ändern |
| `src/behavioral_methods.py` | 2 | ändern (Tabelle ersetzen) |
| `src/behavioral_heuristics.py` | 2 | ändern (Zitate, 2 Verschiebungen) |
| `src/reward.py` | 2, 4 | ändern (v3), erweitern (`decide_for_subject`) |
| `src/offline_learning.py` | 2 | ändern (Gewichts-Snapshot) |
| `src/adaptation.py`, `src/orchestrator.py`, `src/agents/statistical.py` | 2 | ändern (`calibration_acknowledged`) |
| `src/analysis_service.py` | 3, 4 | ändern (`REPORT_ROW_LIMIT`, `decide_for_subject`) |
| `src/batch_runner.py` | 3, 4 | neu; 4: `validate_campaign_config`, Holdout-Zuweisung |
| `src/signal_builder.py`, `src/data_contracts.py` (Transaktionsvertrag), `scripts/generate_transaction_sample.py`, `docs/SIGNAL_DERIVATION_V1.md` | 3b | neu / erweitern |
| `src/offer_catalog.py`, `config/merchants.json`, `src/holdout.py` | 4 | neu |
| `src/catalog_csv_import.py`, `config/offer_catalog.example.csv`, `src/api.py` (Upload-Endpunkte), `scripts/smoke_test_api.py` | 4 | neu / erweitern (4.12) |
| `src/partner_export.py`, `src/attribution.py` | 6 | neu |
| `src/governance_policy.py`, `config/governance_policy.json`, `src/pii_vault.py` (`verify_identity_stability`) | 4, 3b | neu / erweitern |
| `src/subject_erasure.py`, `scripts/erase_subject.py`, `src/api.py` (`/review/doi`), `tests/test_doi_review.py`, `tests/test_subject_erasure.py`, `tests/test_outreach_loop.py`, `tests/test_candidate_provider.py` | 4, 6 | neu (1.3) |
| `docs/DATA_FIELD_VERIFICATION_100K.md` | Gate G2 | neu (von Johannes/Datenteam, nicht vom Implementierungsmodell) |
| `docs/OPERATOR_RUNBOOK.md`, `scripts/list_reason_codes.py`, `scripts/check_runbook.py`, `tests/test_operator_runbook.py` | 7 | neu (Implementierungsmodell, nach Phase 6) |
| `docs/OPERATOR_RUNBOOK_WALKTHROUGH.md` | 7 | neu (von Johannes) |
| `src/recommender/__init__.py`, `gorse_client.py`, `gorse_sync.py`, `candidate_provider.py` | 3 (Null), 4 (Recorded), 5 (Gorse) | neu |
| `src/outcome_store.py` | 6 | erweitern |
| `scripts/decision_snapshot.py`, `scripts/sensitivity_report.py`, `scripts/run_batch.py` | 0, 2, 3 | neu |
| `config/offer_catalog.example.json`, `deploy/gorse/*` | 4, 5 | neu |
| `tests/test_simulation.py`, `test_decision_snapshot.py`, `test_sensitivity.py`, `test_batch_runner.py`, `test_decide_for_subject.py`, `test_offer_catalog.py`, `test_signal_builder.py`, `test_identity_check.py`, `test_holdout.py`, `test_governance_policy.py`, `test_catalog_csv_import.py`, `test_attribution.py`, `test_partner_export.py`, `test_gorse_client.py`, `test_gorse_sync.py`, `test_gorse_integration.py` | je Phase | neu |
| `docs/PRODUCT_VISION_V2.md` (Glossar), `docs/FORMULA_AUDIT_FABLE_BRIEFING.md` (Rev. 4), `docs/RECOMMENDER_OPERATIONS.md` | 4, 2, 5 | ändern / neu |
