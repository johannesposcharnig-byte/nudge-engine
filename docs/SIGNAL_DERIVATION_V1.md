# Signalableitungen v1

> Auszug aus §3.5 der unveränderten Architektur-Spezifikation v1.3. Alle Ableitungen sind `signal_builder_v1_expert_prior_not_validated` und benötigen Johannes' fachliche Prüfung in Gate G1, bevor echte Daten verarbeitet werden.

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
| `resistance_signal` | **Korrigiert, 2026-10-26 (Befund Johannes):** nicht mehr pauschal `absent`. `= ignored_ratio` (dieselbe Größe, die `fatigue_signal` bereits berechnet: wiederholtes Nicht-Reagieren auf zugestellte Angebote trotz Exposure); keine Exposures → **absent** (nie stillschweigend 0). Proxy für psychologische Reaktanz (Brehm 1966), **kein** aus Verhalten abgeleitetes Persönlichkeitsmerkmal — bleibt damit im nach `docs/CUSTOMER_MODEL_RESEARCH_GATE.md` erlaubten Bereich ("beobachtetes Muster", nicht "zugewiesene Eigenschaft"). Korreliert aktuell mit `fatigue_signal`, bis eine unabhängige Quelle (z. B. explizite Ticket-Beschwerden, siehe `docs/TICKET_SIGNAL_RESEARCH_GATE.md`, geplant) beide trennt. | `[EXPERT_PRIOR]`; dieselbe Evidenzbasis wie `fatigue_signal`, bewusst offengelegt |
| `intention_signal` | `1.0` wenn `target_category` in erklärten Präferenzen, sonst absent | deterministisch |
| `peer_norm_signal` | Anteil der Referenzgruppe mit `purchase` bei `target_merchant_id` (oder in `target_category`, wenn kein Merchant) im `recent_window` | `[STRUKTUR]` |
| `peer_reference_group_valid` | Referenzgruppe = alle Subjekte mit gleicher Top-Kategorie (höchster decayed Kaufanteil); `True` wenn Größe ≥ `peer_group_min_size` | `[EXPERT_PRIOR]` 50 |
| `subject_below_norm` | `decayed_purchase_count(target_category)` < Median der Referenzgruppe | deterministisch |
| `deposit_to_spend_latency_norm` | `min(1, median(Tage Einzahlung → erste Ausgabe danach) / 30)`; wird **nur gespeichert, nicht als Engine-Signal verwendet** (Richtung für Present-Bias-Heuristik fachlich unklar; Johannes entscheidet in G1) | BEWUSST OFFEN |
| `switching_cost_signal`, `loss_salience`, `option_count`, `attention_signal`, `uncertainty_signal`, `deadline_pressure` (Personenebene) | **nicht ableitbar aus Transaktionsdaten → absent** | Konsequenz: Methoden, die nur davon abhängen, sind für Transaktionsdaten blockiert (`default` nur über `friction_signal`, `cognitive_ease`/`simplification` nur über `friction_signal`). `deadline_pressure` kommt ausschließlich aus dem Katalog. `resistance_signal` nicht mehr in dieser Zeile — siehe eigene Zeile oben. |
| `consent`, `consent_recommender_profiling`, `vulnerability_flag` | **nie abgeleitet**, nur CRM-Feld | fehlt → bestehende Gates (hold / no_action) |
| `journey_stage` | nicht gesetzt (→ `_journey_fit` neutral 0.5) | `[STRUKTUR]` v1 |

## Gate G1

Bitte jede Tabellenzeile fachlich bestätigen oder als Revision der Architektur-Spezifikation korrigieren. Bis dahin ist der Builder nur für synthetische Historien freigegeben.
