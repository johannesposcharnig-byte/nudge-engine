# Wirkungswissen: Woher weiß die Framing-Engine, was bei einer Person wirkt?

> **Status:** Analyse und Planungsvorschlag, **noch nicht** in die Spezifikation
> übernommen. Erstellt am 2026-10-26 (Claude Opus 5.5) auf Basis des Codes, wie
> Codex ihn bis einschließlich Phase 6 gebaut hat (Commit `bde7818`, 384 Tests
> grün). Grundlage sind Code-Lektüre und eine Messung an der echten Pipeline
> (`docs/analysis/probe_wirkungswissen.py`, reproduzierbar).
> **Anlass:** Frage von Johannes: "Gorse liefert die Daten an die Framing-Engine.
> Aber woher soll die Framing-Engine wissen, was bei der Person wirkt? Da müssten
> doch zusätzliche Daten einfließen."
> **Adressat:** Johannes für die Entscheidungen in Abschnitt 10; danach
> Überführung in Spezifikation 1.4 und Codex-Session.

---

## 0. Kurzantwort

Die Frage trifft eine echte Lücke. Die Framing-Engine weiß heute, **in welcher
Lage** eine Person ist (aktiv oder nicht, ermüdet oder nicht, Merchant bekannt
oder nicht). Sie weiß **nicht**, **worauf** die Person reagiert. Es gibt im
gebauten System keinen Datenweg, über den Reaktionswissen in die Methodenwahl
gelangen könnte, und vier Brüche im Lernkreislauf verhindern, dass es später
entsteht.

Gemessen an 2 000 synthetischen Personen in der echten Pipeline:

| Befund | Messwert |
|---|---|
| Komponenten von `action_fit`, die über alle Personen, Angebote und Methoden **konstant** sind | 5 von 6 (nur `mechanism_barrier_fit` variiert) |
| `historical_response_fit`, die Komponente für "was hat bei ihr gewirkt" (Gewicht 25 %) | immer 0.5, bei jeder Person |
| Gewählte Methode = die Methode, auf die die Person tatsächlich am stärksten reagiert (synthetisch vorgegeben, unabhängig von allen Signalen) | 465 von 1 802 = 26 %, das ist exakt Zufallsniveau |
| Aktive Entscheidungen, bei denen die Framing-Bewertung ein **anderes** Angebot wählt als das relevanteste (eigener Stamm-Merchant, Rang 1) | 1 015 von 1 802 = 56 %, auch bei Personen mit 8 Besuchen beim eigenen Merchant |

Der dritte Wert ist per Konstruktion Zufall, weil das System keinen Kanal für
Reaktionswissen hat. Genau das ist der Punkt: Selbst wenn die Daten existierten,
käme heute nichts davon an.

Und ja, es gibt mehr Zusammenhänge als bisher gedacht. Abschnitt 5 benennt zehn,
die in der Spezifikation als getrennte Bausteine behandelt sind, aber
miteinander wechselwirken.

---

## 1. Datenfluss heute (Ist-Stand Code, 2026-10-26)

```text
 AUFTRAGGEBER / CRM                      PLATTFORM-INTERN                     PARTNER
 ─────────────────────                   ─────────────────                    ───────
 Transaktionen (purchase)  ─┐            Angebotskatalog (CSV/JSON) ─┐        Angebote (über
 Einzahlungen (deposit)     │            Merchant-Register           │         Katalog-Upload)
 Präferenzen (Kategorien)   │            Kampagnen-Config            │
 CRM-Flags (consent,        │            Governance-Policy           │
   vulnerability, DOI,      │                                        │
   channels_available)      │                                        │
 Zustell-Rückmeldung (opt.) │                                        │
                            ▼                                        │
              ┌─────────────────────────┐                            │
              │ Security / PII-Vault /  │                            │
              │ Identitäts-Check        │ → subject_id (HMAC)        │
              └────────────┬────────────┘                            │
                           ▼                                         │
              ┌─────────────────────────┐                            │
              │ Signal-Builder (2 Pässe)│ → Signalvektor pro Person  │
              └──────┬──────────┬───────┘                            │
                     │          │ purchase, redeemed, clicked        │
                     │          ▼                                    │
                     │   ┌─────────────┐                             │
                     │   │   Gorse     │ → Merchant-Rangliste        │
                     │   └──────┬──────┘                             │
                     │          ▼                                    ▼
                     │   Kandidaten: own_merchants / Gorse → Merchant → aktive Angebote
                     ▼          ▼
              ┌──────────────────────────────────────────────────────────────┐
              │ decide_for_subject: pro Angebot rank_actions_for_person      │
              │   Fit (Theorie + Signale) − Risiko − Kosten vs. no_action    │
              │   Auswahl über Angebote: höchster Reward, Rang nur Tie-Break │
              └──────────────────────┬───────────────────────────────────────┘
                                     ▼
                Review-Pack → Freigabe → Manifest (Methode, Kanal, Variante)
                                     ▼
                Outreach-Export → Auftraggeber spielt aus
                                     │
                                     └─► offer_received-Ereignis (NUR offer_id, merchant_id)
                                         zurück in den Ereignisstrom → nächster Lauf
```

Jede Datenquelle, wohin sie geht, was sie bewirkt:

| Quelle | Wird im Signal-Builder zu | Wirkt auf | Bemerkung |
|---|---|---|---|
| `purchase` | `activation_gap`, `progress_made`, `own_merchants`, `trust_gap_signal`, Peer-Signale | Targeting, Fit von `progress_feedback`, `transparency_explanation`, `social_proof` | Hauptquelle. Zusätzlich Gorse-Training. |
| `deposit` | `deposit_to_spend_latency_norm` | **nichts** (gespeichert, unbenutzt, G1-Entscheidung offen) | Stärkster Timing-Hebel, zugleich Liquiditäts-Proxy (Z10). |
| `preference_stated` | `intention_signal` (nur: Zielkategorie in Präferenzen ja/nein) | nur `commitment` (optionaler Enabler; nicht im Kampagnen-Default) | Faktisch ungenutzt. |
| `offer_received` | `recent_nudge_count`, `fatigue_signal`, Basisquote | Kontaktgrenze, Dämpfer, `no_action`-Utility | Trägt **keine Methode** (B1). |
| `offer_clicked`, `offer_redeemed` | `friction_signal`, Ignorierquote, eigene Einlösequote | Dämpfer, `no_action`-Utility; Gorse positiv | Nicht nach Methode aufgeschlüsselt. |
| CRM-Flags | Gates | Eligibility | korrekt, keine Lücke |
| Katalog-Signale | `offer_signals` | Fit (für alle Personen gleich) | Angebotseigenschaft, keine Personeneigenschaft |
| Gorse-Rangliste | Kandidaten-Reihenfolge | **nur Tie-Break** bei der Auswahl | Z1 |
| Theorie (Registry) | Fit-Struktur | Fit | einzige Quelle für "was kann wirken" |

---

## 2. Gemessene Lücke

Messaufbau: 2 000 Personen mit unterschiedlicher Besuchsfrequenz (0 bis 8
Restaurantbesuche in 90 Tagen), zwei Restaurant-Merchants, 0 bis 4 frühere
Ausspielungen mit 30 % Klickquote, plus eine **verdeckte Reaktionsneigung pro
Person und Methode**, die bewusst unabhängig von allen beobachtbaren Signalen
gezogen wurde (sie steht für "worauf diese Person wirklich reagiert"). Echter
Signal-Builder, echte Peer-Statistik, echtes `decide_for_subject`, echter
Beispielkatalog, Targeting "mixed" (eigener Merchant Rang 1, anderer Rang 2).

**Welche Komponente variiert überhaupt?**

| Komponente von `action_fit` | Gewicht | verschiedene Werte über alle Bewertungen |
|---|---|---|
| `mechanism_barrier_fit` | 0.40 | 28 |
| `historical_response_fit` | 0.25 | **1** (immer 0.5) |
| `current_state_fit` | 0.15 | **1** (immer 0.5) |
| `journey_fit` | 0.10 | **1** (immer 0.5) |
| `channel_fit` | 0.10 | **1** (immer 1.0) |
| `trait_proxy_fit` | Cap | **1** (immer 0.0) |

60 % des Gewichts sind in der Praxis eine Konstante. Ursache: Die Felder, die
diese Komponenten lesen (`clicked_nudge`, `renewed`, `journey_stage`,
Heuristik-Signale wie `loss_salience`), erzeugt der Signal-Builder aus
Transaktionsdaten nicht. Das ist kein Programmierfehler von Codex, sondern eine
Lücke, die in Spezifikation 1.3 als D6 benannt, aber auf "später" verschoben
wurde. Dieses "später" hat keinen Datenweg.

**Wovon hängt die gewählte Methode ab?**

| Lage der Person | gewählte Methode |
|---|---|
| wenig aktiv, keine Ermüdung | 71 % Transparenz, 29 % Gewinn-Rahmung |
| wenig aktiv, ermüdet | 72 % Transparenz, 17 % keine Ansprache, 11 % Gewinn-Rahmung |
| sehr aktiv, keine Ermüdung | 52 % Gewinn-Rahmung, 48 % Transparenz |
| sehr aktiv, ermüdet | 51 % Transparenz, 32 % keine Ansprache, 16 % Gewinn-Rahmung |

Die Methodenwahl ist eine Funktion von Aktivität, Ermüdung und
"Merchant bekannt ja/nein". Das ist Personalisierung nach **Lage**, nicht nach
**Wirkung**.

---

## 3. Fünf Brüche im Lernkreislauf

Selbst nach Monaten im Betrieb würde das System heute nicht lernen, was wirkt.

| # | Bruch | Fundstelle | Folge |
|---|---|---|---|
| B1 | Das zurückgeschriebene `offer_received`-Ereignis enthält nur `offer_id` und `merchant_id`, nicht Methode, Kanal, Variante. Das Manifest kennt sie, der Signal-Builder liest aber nur Ereignisse. | `src/outreach_loop.py:57-62` | Eine Reaktion lässt sich pro Person keiner Methode zuordnen. |
| B2 | Holdout-Personen werden mit `control_group` blockiert; welche Methode und welches Angebot sie **bekommen hätten**, wird nicht berechnet und nicht protokolliert. | `src/reward.py:352`, Decision-Log | Der Holdout misst nur "Ansprache ja/nein", nie "welche Methode". |
| B3 | Die Methodenwahl ist deterministisch (immer die bestbewertete). Keine Zufallskomponente, keine protokollierte Zuweisungswahrscheinlichkeit. | `src/reward.py:875-883` | Methode und Personenlage sind vollständig gekoppelt. Ein Methodenvergleich ist konfundiert (Spec V2 §7 verlangt "positivity/overlap"). |
| B4 | Der Lernpfad vergleicht eine Methode mit **allen** Zeilen, deren Aktion `no_action` war, nicht mit dem Holdout. Darin stecken blockierte, ermüdete und unpassende Personen. | `src/offline_learning.py` `estimate_action_effects` | Jede Effektschätzung wäre verzerrt, typischerweise zu positiv. |
| B5 | `historical_response_fit` liest personenbezogene Felder, die die Pipeline nie erzeugt, und ist ohnehin nicht methodenspezifisch. | `src/reward.py:389-397` | Der vorgesehene Kanal für Wirkungswissen ist tot. |

B1, B2 und B3 haben eine gemeinsame Eigenschaft: **Daten, die heute nicht
protokolliert werden, lassen sich später nicht rekonstruieren.** Jeder Live-Lauf
vor ihrer Behebung erzeugt Ausspielungen, aus denen nie gelernt werden kann.

---

## 4. Fünf Wissensquellen für "was wirkt"

| # | Quelle | Frage, die sie beantwortet | Daten | Status |
|---|---|---|---|---|
| W1 | Theorie | Was **kann** in dieser Lage wirken? | Methoden-Registry, Zitate, Fit-Struktur | vorhanden, geprüft |
| W2 | Erklärte Präferenzen | Was **will** die Person? | Präferenzfelder aus der App (Q1 nennt "Präferenzdaten"), Präferenzcenter | heute nur Kategorien, faktisch ungenutzt |
| W3 | Individuelle Reaktionshistorie | Was hat **bei ihr** gewirkt, was nicht? | Ausspielung mit Methode/Kanal/Variante, Öffnung, Klick, Einlösung, Abmeldung, "kein Interesse" | Rohdaten teilweise da, nicht verknüpft (B1) |
| W4 | Segment-Evidenz | Was wirkt bei **Personen in ihrer Lage**? | Randomisierte Methodenzuweisung plus Holdout-Schattenentscheidung | fehlt (B2, B3, B4) |
| W5 | Kontext und Zeitpunkt | **Wann** wirkt es? | Besuchsrhythmus (Wochentag, Uhrzeit), Angebotsablauf, Einzahlungszeitpunkte | Rohdaten da, ungenutzt |

Die Forschung stützt deine Intuition: Menschen reagieren systematisch
unterschiedlich auf Überzeugungsmechanismen, und diese Unterschiede sind aus
Reaktionsdaten lernbar ("persuasion profiling": Kaptein & Eckles 2012,
*Heterogeneity in the Effects of Online Persuasion*, Journal of Interactive
Marketing 26(3); Kaptein, Markopoulos, de Ruyter & Aarts 2015, *Personalizing
persuasive technologies*, International Journal of Human-Computer Studies 77).
Diese Studien arbeiten aber mit vielen Kontakten pro Person. Abschnitt 6 zeigt,
warum das hier nicht gilt und was daraus folgt.

---

## 5. Zehn Zusammenhänge, die bisher getrennt behandelt wurden

| # | Zusammenhang | Wie er sich heute äußert | Konsequenz |
|---|---|---|---|
| Z1 | **Relevanz × Framing.** Ob eine Person einlöst, hängt davon ab, *ob das Angebot passt* und *wie es gerahmt ist*. Die Auswahl über Angebote nutzt nur die Rahmung; die Relevanz ist Tie-Break. | 56 % der Entscheidungen wählen nicht das relevanteste Angebot. Besonders: "nie besucht" erzeugt maximale Transparenz-Eignung und zieht das Discovery-Angebot vor den Stamm-Merchant. | Die Framing-Schicht entscheidet faktisch auch "was". Das widerspricht deinem Zwei-Schichten-Konzept ("Gorse = wer/was, Framing = wie"). |
| Z2 | **Recommender lernt aus den eigenen Nudges.** `redeemed` und `clicked` sind in Gorse positive Signale. | Was die Engine bewirbt, wird eingelöst, gilt Gorse dann als Vorliebe und wird stärker empfohlen. | Selbstverstärkende Schleife zugunsten beworbener Partner; Gorse lernt die Engine statt der Kundschaft. |
| Z3 | **Methode × Formulierung.** Pro (Angebot, Methode, Kanal) gibt es genau eine freigegebene Variante. | Eine schlecht geschriebene Gewinn-Rahmung sieht aus wie "Gewinn-Rahmung wirkt nicht". `variant_id` steht im Manifest, nicht im Decision-Log. | Gelernt wird "Methode wie in Variante X umgesetzt", nicht "Methode". Muss protokolliert und so interpretiert werden. |
| Z4 | **Methode × Kanal.** Erinnerungen funktionieren anders als Push als per E-Mail; Transparenz braucht Platz. | Kanal wird nach fester Priorität gewählt, unabhängig von der Methode. | Kanal muss mitprotokolliert und im Lernen als Segment-Merkmal geführt werden. |
| Z5 | **Methode × Zeitpunkt.** Eine Erinnerung am Abend vor dem üblichen Restaurantbesuch ist eine andere Intervention als dieselbe Erinnerung am Montagmorgen. | Versand zum Batch-Zeitpunkt (wöchentlich). | Zeitpunkt ist eine eigene Stellgröße (W5). |
| Z6 | **Wiederholung derselben Methode.** Allgemeine Ermüdung wird gezählt, Gewöhnung an *denselben* Mechanismus nicht. | Dieselbe Rahmung kann dreimal im Monat kommen. | Methodenspezifischer Dämpfer nötig. |
| Z7 | **Katalog × Lernen.** Welche Methoden erlaubt sind, legt der Katalog pro Angebot fest, oft pro Partner. | Methode und Partner/Kategorie sind gekoppelt. | Methodenvergleiche nur innerhalb eines Angebots oder mit Partner als Segment-Merkmal. |
| Z8 | **Holdout × Methodenlernen.** | B2 | Holdout braucht eine Schattenentscheidung. |
| Z9 | **Erfolg verändert die Lage.** Eine Einlösung ist ein Kauf, senkt `activation_gap`, macht die Person "aktiv" und ändert damit die nächste Methode. | Beobachtbar in Abschnitt 2: Aktivität bestimmt die Methode. | Die Engine wechselt nach einem Erfolg tendenziell die Methode, die gerade gewirkt hat. Reaktionswissen muss diese Kopplung überstimmen können. |
| Z10 | **Liquidität × Timing × Schutz.** Der Zeitpunkt nach einer Einzahlung ist vermutlich der stärkste Timing-Hebel. Er ist zugleich ein Liquiditätsmerkmal. | `deposit_to_spend_latency_norm` wird berechnet, aber nicht genutzt. | Gleiche Logik wie beim Ausschluss der Ausgabehöhe (Runde 2 Nr. 20). Zusätzlich verbietet Art. 5(1)(b) der EU-KI-Verordnung (VO 2024/1689) KI-Systeme, die Verwundbarkeiten aufgrund einer "besonderen sozialen oder wirtschaftlichen Situation" ausnutzen. Ausschluss, bis juristisch geklärt. |

---

## 6. Was realistisch lernbar ist

Die folgenden Basisquoten sind **Annahmen zur Illustration**. Die echte
Einlösequote des Auftraggebers ist nicht bekannt.

**Segment-Ebene:** Personen pro Methode, um zwei Methoden statistisch zu
unterscheiden (Signifikanzniveau 0.05 zweiseitig, Power 0.8):

| Basisquote | relativer Unterschied | Personen pro Methode |
|---|---|---|
| 2 % | 30 % | 9 795 |
| 5 % | 30 % | 3 777 |
| 5 % | 50 % | 1 468 |
| 10 % | 30 % | 1 771 |
| 20 % (Klicks) | 30 % | 768 |

Bei 100 000 Kunden ist das in wenigen Läufen pro Kampagne erreichbar, **wenn**
die Methoden zufällig zugewiesen werden (B3) und der Vergleich gegen den Holdout
korrekt läuft (B2, B4).

**Individuelle Ebene:** Bei der Kontaktgrenze von 3 pro Monat bekommt eine
Person höchstens 36 Ausspielungen im Jahr.

| Methoden im Wechsel | Kontakte je Methode und Jahr | erwartete Einlösungen bei 5 % | erwartete Klicks bei 20 % |
|---|---|---|---|
| 2 | 18 | 0.9 | 3.6 |
| 3 | 12 | 0.6 | 2.4 |
| 4 | 9 | 0.5 | 1.8 |

**Konsequenz, und das ist die wichtigste Aussage dieses Dokuments:** "Was bei
*dieser* Person wirkt" ist aus Einlösungen pro Person praktisch nicht lernbar,
weil die Kontaktgrenze zu wenige Beobachtungen erlaubt. Realistisch und
belastbar ist eine Kombination aus:

1. **Segment-Evidenz (W4)** als Hauptquelle: was bei Personen in derselben Lage wirkt.
2. **Erklärten Präferenzen (W2)** als stärkste individuelle Quelle: wenige Felder, sofort wirksam, rechtlich am saubersten.
3. **Individuellen Negativsignalen (W3)**: Abmeldung, "kein Interesse", wiederholtes Ignorieren derselben Methode. Ein einziges Negativsignal ist aussagekräftiger als zehn ausbleibende Einlösungen.
4. **Schwacher individueller Anpassung (W3)** über Klicks, stark zum Segment hin geschrumpft.

Die Sorge, dass "zusätzliche Daten" nötig sind, ist berechtigt. Die wichtigsten
zusätzlichen Daten sind aber nicht neue Quellen über die Person, sondern die
eigenen Ausspielungen, richtig protokolliert und kontrolliert variiert.

---

## 7. Zielarchitektur: die Wirkungs-Schicht

```text
                         ┌───────────── W2 Präferenzen (Hard-Constraints, Enabler)
                         │   ┌───────── W5 Zeitpunkt (Versand-Slot)
                         ▼   ▼
 Signal-Builder ──► Lage-Signale ──► Theorie-Fit (W1) ──► zulässige Methoden + Indifferenzband
                                                              │
 Wirkungs-Speicher ─► Segment-Evidenz (W4) ──────────────────►│  Zuweisung:
   (Decision-Log +  ─► individueller Index (W3) ──────────────►│  Theorie begrenzt,
    Rückmeldungen)                                             │  Evidenz wählt,
        ▲                                                      │  Zufallsanteil protokolliert
        │                                                      ▼
        │                        Angebot nach Relevanz (Gorse/eigene Merchants), Methode nach Wirkung
        │                                                      ▼
        │                                       Manifest + Ereignis MIT Methode, Kanal,
        │                                       Variante, Propensity, run_id
        │                                                      ▼
        └──── Öffnung / Klick / Einlösung / Abmeldung / "kein Interesse" ◄── Ausspielung
              Holdout: Schattenentscheidung "hätte bekommen"
```

### 7.1 Protokollierung (die Daten, die sonst für immer fehlen)

- `offer_received`-Ereignis erhält in `value`: `method`, `channel`, `variant_id`, `run_id`, `propensity`, `assignment` (`exploit` oder `explore`).
- Decision-Log erhält: `assigned_method`, `propensity`, `eligible_methods`, `indifference_band`, `offer_relevance_rank`, `variant_id`, `channel`, `holdout_shadow: bool`, `segment_key`.
- Holdout-Personen: Die Entscheidung wird vollständig berechnet, **als wären sie Treatment**, einschließlich zufälliger Methodenzuweisung, protokolliert mit `holdout_shadow = true`, und dann nicht ausgespielt.

### 7.2 Zuweisung: Theorie begrenzt, Evidenz wählt

1. Theorie liefert die zulässigen Methoden wie heute (Gates, Fit, Risiko, Abstand zu `no_action`).
2. **Indifferenzband** `[EXPERT_PRIOR]`: alle zulässigen Methoden, deren Reward höchstens `0.05` unter dem besten liegt (derselbe Wert wie `no_action_margin`, damit eine Skala gilt). Innerhalb des Bands kann die Theorie nicht sinnvoll unterscheiden.
3. **Ohne zulässige Segment-Evidenz:** gleichverteilte Zufallswahl innerhalb des Bands.
4. **Mit zulässiger Segment-Evidenz:** Methode mit bestem `evidence_score` innerhalb des Bands.
5. **Explorationsboden** `[EXPERT_PRIOR]` 10 %: in diesem Anteil wird gleichverteilt über **alle** zulässigen Methoden gewählt, damit auch die Theorie selbst überprüfbar bleibt.
6. Zufall ist deterministisch geseedet aus `(run_id, subject_id, offer_id)`. Die Wahrscheinlichkeit der gewählten Methode (`propensity`) wird analytisch berechnet und protokolliert. Damit sind spätere Auswertungen mit inverser Wahrscheinlichkeitsgewichtung (Horvitz & Thompson 1952) und doppelt robuste Off-Policy-Auswertung (Dudík, Langford & Li 2011) möglich; `formulas.py` sieht DR-OPE bereits als Governance-Checkliste vor.
7. `loss_frame` nimmt nie an Exploration teil. Exploration wählt nur unter Methoden, die für die Kampagne bereits freigegeben sind; sie erweitert nie den Methodenraum.

Das ist ein kontextueller Bandit in seiner einfachsten, auditierbaren Form (vgl.
Li, Chu, Langford & Schapire 2010, WWW). Thompson Sampling wäre statistisch
effizienter, macht aber die Propensity schwer berechenbar; für Version 1 nicht
empfohlen.

### 7.3 Segment-Evidenz (W4)

- **Segment-Schlüssel, vorab festgelegt** `[STRUKTUR]`: `candidate_source` (eigener Merchant oder Discovery) × Aktivitätsstufe (`progress_made` in Dritteln) × `channel`. Höchstens 18 Segmente; Partner geht als zusätzliches Merkmal nur ein, wenn genug Fälle vorliegen (Z7).
- **Schätzer:** pro (Segment, Methode) Einlösequote der Behandelten minus Einlösequote der Holdout-Personen, deren Schattenzuweisung dieselbe Methode war. Weil die Zuweisung innerhalb des Bands zufällig und unabhängig vom Holdout ist, sind beide Gruppen vergleichbar. Intervall mit dem bestehenden Welch-t.
- **Mehrfachtests:** Benjamini-Hochberg über alle (Segment, Methode)-Paare eines Laufs (Spec V2 §11 verlangt das bereits).
- **Zulässigkeit:** über die bestehende `claim_permissions.py` und die drei Gates des Offline-Learnings. Keine neue Freigabelogik.
- **Korrektur von B4:** `estimate_action_effects` vergleicht nur noch mit Holdout-Schattenzeilen derselben Methode.

### 7.4 Individueller Wirkungsindex (W3)

Für Person `i` und Methode `m`, mit Klicks als Reaktionssignal (Einlösungen sind
pro Person zu selten, Abschnitt 6):

```text
q_im   = (κ · q_s,m + k_im) / (κ + e_im)        geschrumpfte Klickquote der Person für Methode m
q_i    = geschrumpfte Klickquote der Person über alle anderen Methoden (gleiche Formel)
index  = q_im / (q_im + q_i)                     in [0, 1], ohne Daten exakt 0.5
```

`k_im` Klicks, `e_im` Ausspielungen der Methode bei der Person, `q_s,m`
Segment-Klickquote der Methode, `κ = 10` `[EXPERT_PRIOR]` Schrumpfungsstärke.

`historical_response_fit(m)` wird durch `index` ersetzt. Ohne Daten ergibt das
0.5, also genau den heutigen Neutralwert: Die Änderung ist rückwärtskompatibel
und behebt B5 und D6.

Zusätzlich ein **methodenspezifischer Dämpfer** (Z6): `same_method_recent_count`
in 30 Tagen `[EXPERT_PRIOR]`, normiert auf die Kontaktgrenze.

### 7.5 Erklärte Präferenzen (W2)

Erklärte Präferenzen wirken als **Hard-Constraints**, nicht als Fit-Gewicht,
weil sie Willensäußerungen sind:

| Präferenz | Wirkung |
|---|---|
| bevorzugte Kanäle | `reachable_channels` nur daraus |
| maximale Kontakte pro Monat | persönliche Kontaktgrenze, nur strenger als die Policy (Mechanik aus 4.10 existiert) |
| "keine Erinnerungen" | `timely_reminder`, `just_in_time_intervention` gesperrt |
| Kategorien von Interesse | wie heute; zusätzlich Discovery nur in genannten Kategorien |
| optional eine Frage "Was ist dir bei Angeboten wichtig?" (sparen, Neues entdecken, nichts verpassen, egal) | Enabler für Gewinn-Rahmung, Discovery-Targeting, Erinnerung. Explizite Aussage, keine Persönlichkeitsableitung; damit nicht unter den 10-%-Proxy-Cap. |

### 7.6 Zeitpunkt (W5)

Aus Kaufzeitpunkten: häufigster Besuchswochentag und typische Tageszeit in der
Zielkategorie. Das Manifest erhält `planned_send_at` = Vorabend des typischen
Besuchstags `[EXPERT_PRIOR]`, innerhalb der Batch-Woche. Der Batch bleibt
wöchentlich, nur der Versand wird gestaffelt. Einzahlungszeitpunkte werden
**nicht** verwendet (Z10). Die Ablaufnähe eines Angebots wirkt weiter über
`deadline_pressure`; Inman & McAlister (1994), *Do Coupon Expiration Dates
Affect Consumer Behavior?*, Journal of Marketing Research 31(3), zeigen die
Einlösespitze kurz vor Ablauf, was die Ableitung aus `valid_until` stützt.

### 7.7 Relevanz zuerst (Z1)

Auswahl über Angebote lexikografisch: zuerst das relevanteste Angebot (eigener
Merchant bzw. Gorse-Rang), dessen beste Methode `no_action` um die Marge
schlägt; erst wenn das relevanteste Angebot keine solche Methode hat, das
nächste. Der Gorse-Score fließt weiterhin **nicht** in Fit oder Reward (R4
bleibt). Damit gilt wieder die ursprüngliche Arbeitsteilung: Recommender
entscheidet *was*, Framing entscheidet *wie* und *ob*.

### 7.8 Getrennte Lernziele (Z2)

| Schicht | lernt aus | nicht aus |
|---|---|---|
| Gorse (wer/was) | organischen Käufen | Einlösungen und Klicks auf eigene Ausspielungen |
| Wirkungs-Schicht (wie) | Reaktionen auf Ausspielungen | organischen Käufen |

Umsetzung: Käufe, die einer Ausspielung zugeordnet sind (Attribution 4.6),
gehen als `purchase_induced` an Gorse und sind dort Lese-, nicht
Positiv-Feedback. `redeemed` und `clicked` wechseln in Gorse ebenfalls zu
Lese-Feedback.

### 7.9 Negativsignale (W3)

Neue Ereignistypen: `unsubscribed` (mit `channel` oder `category`),
`not_interested` (mit `offer_id`, `merchant_id` oder `category`), `complaint`.
Wirkung: `unsubscribed` und `complaint` als Gates, `not_interested` sperrt
Merchant oder Kategorie für 90 Tage `[EXPERT_PRIOR]` und zählt im
Wirkungsindex als negative Reaktion auf die ausgespielte Methode.

---

## 8. Schutzregeln für Wirkungslernen

Individuelles Wirkungslernen heißt in der Literatur "persuasion profiling". Es
ist das ethisch sensibelste Element des Systems. Zusätzlich zu den bestehenden
Gates:

1. **Lernraum = Freigaberaum.** Die Wirkungs-Schicht wählt nur unter Methoden, die Theorie-Gates, Governance und Kampagnenfreigabe bereits erlaubt haben. Sie kann nichts freischalten.
2. **Keine Liquiditäts- oder Ausgabenmerkmale** in Wirkungsindex, Segment-Schlüssel oder Zeitpunkt-Logik (Z10).
3. **`loss_frame` nie in Exploration**, und im Wirkungsindex nur, wenn Governance-Review vorliegt.
4. **Monitoring:** Wenn eine Methode mit Risikostufe "medium" in einem Segment mit überdurchschnittlicher Ermüdung oder Beschwerdequote bevorzugt wird, entsteht ein Anomalie-Flag im Review-Pack (Mechanik aus 4.16).
5. **Widerspruch gegen Direktwerbung** (DSGVO Art. 21 Abs. 2 und 3) beendet jede Verarbeitung für Direktwerbung einschließlich Profiling; das deckt der bestehende `consent_withdrawn`-Pfad ab und muss den Wirkungs-Speicher mit erfassen (Erweiterung von 4.14).
6. **Juristische Prüfung (G3) erweitern** um die Frage, ob individuelle Wirkungsindizes eine eigene Rechtsgrundlage oder Transparenzhinweise erfordern.

Die Literaturangaben in diesem Dokument stammen aus meinem Wissen und wurden
nicht live gegen die Originale geprüft. Vor externer Verwendung gegenprüfen.

---

## 9. Bauplan

### Stufe A: Protokollierung und Reparaturen (vor dem ersten Live-Lauf)

Keine neuen Datenquellen nötig. Ziel: Jeder Live-Lauf erzeugt ab dem ersten Tag
auswertbare Daten.

| # | Änderung | Dateien | Akzeptanz (Vorschlag) |
|---|---|---|---|
| A1 | Ereignis mit Methode, Kanal, Variante, run_id | `outreach_loop.py`, `signal_builder.py` | Ereignis aus Manifest enthält alle fünf Felder |
| A2 | Decision-Log-Felder aus 7.1 | `outcome_store.py`, `batch_runner.py` | jede Zeile hat `propensity` und `segment_key` |
| A3 | Holdout-Schattenentscheidung | `reward.py`, `batch_runner.py` | Holdout-Zeilen tragen `assigned_method`, werden nicht exportiert |
| A4 | Lernpfad vergleicht nur mit Holdout-Schatten derselben Methode (B4) | `offline_learning.py` | Blockierte `no_action`-Zeilen fließen nie in die Kontrollgruppe |
| A5 | Relevanz zuerst (Z1) | `reward.py::decide_for_subject` | In der Messung aus Abschnitt 2 wird bei vorhandener zulässiger Methode immer Rang 1 gewählt |
| A6 | Getrennte Lernziele (Z2) | `gorse_sync.py`, `deploy/gorse/config.toml` | Gorse erhält nur organische Käufe als Positiv-Feedback |

Aufwand geschätzt 3 bis 4 Tage. Shadow-Läufe dürfen weiterlaufen, weil sie
nichts ausspielen; **der erste Live-Lauf sollte erst nach Stufe A erfolgen.**

### Stufe B: Wirkungslernen auf eigenen Daten

| # | Änderung | Dateien |
|---|---|---|
| B1 | Zuweisung mit Indifferenzband und Explorationsboden (7.2) | `reward.py` |
| B2 | Reaktionszähler pro Person und Methode, methodenspezifischer Dämpfer | `signal_builder.py` |
| B3 | Segment-Schätzer mit Benjamini-Hochberg (7.3) | `offline_learning.py`, neues `src/response_learning.py` |
| B4 | Individueller Wirkungsindex ersetzt `historical_response_fit` (7.4) | `reward.py` |
| B5 | Sensitivitätstest erweitert um κ, Bandbreite, Explorationsanteil | `scripts/sensitivity_report.py` |
| B6 | Wiederholung der Messung aus Abschnitt 2 als Regressionstest: Trefferquote muss mit wachsender Historie über Zufallsniveau steigen | `tests/test_response_learning.py` |

Aufwand geschätzt 5 bis 7 Tage. Kann parallel zu den ersten Live-Läufen gebaut
werden, weil Stufe A die nötigen Daten bereits sammelt.

### Stufe C: Neue Datenquellen (abhängig vom Auftraggeber)

| # | Änderung | Voraussetzung |
|---|---|---|
| C1 | Präferenzfelder als Constraints (7.5) | Liste der vorhandenen Präferenzfelder, ggf. Präferenzcenter |
| C2 | Negativsignale (7.9) | Lieferbarkeit von Abmeldung, "kein Interesse", Beschwerde |
| C3 | Zustell-, Öffnungs-, Klick-Rückmeldung | Follow-up 11 aus Spec 1.3; ist jetzt **kritisch**, weil der Wirkungsindex auf Klicks beruht |
| C4 | Versand-Slot aus Besuchsrhythmus (7.6) | Ausspielsystem muss zeitversetzt versenden können |
| C5 | Zwei Varianten pro Methode (Z3) | Content-Freigabe pro Kampagne doppelt so groß |

---

## 10. Entscheidungen für Johannes

| # | Frage | Empfehlung |
|---|---|---|
| E1 | Darf das System Methoden kontrolliert zufällig zuweisen (Indifferenzband plus 10 %), damit es lernen kann? | **Ja.** Ohne Variation bleibt es dauerhaft im Kaltstart. Jede gewählte Methode ist vorher freigegeben. |
| E2 | Relevanz zuerst bei der Angebotswahl? | **Ja.** Stellt dein ursprüngliches Zwei-Schichten-Konzept wieder her. |
| E3 | Gorse nur aus organischen Käufen lernen lassen? | **Ja.** Verhindert die Selbstverstärkung zugunsten beworbener Partner. |
| E4 | Einzahlungszeitpunkte für Timing nutzen? | **Nein**, bis juristisch geklärt. |
| E5 | Welche Präferenzfelder liefert die App heute (Q1 "Präferenzdaten")? Ist ein Präferenzcenter möglich? | Frage an dich bzw. den Auftraggeber. |
| E6 | Kann der Auftraggeber Abmeldung, "kein Interesse" und Beschwerden als Ereignisse liefern? | Frage an den Auftraggeber. |
| E7 | Liefert das Ausspielsystem Öffnungen und Klicks zurück? | Frage an den Auftraggeber; ohne Klicks funktioniert der individuelle Index nicht, nur die Segment-Ebene über Einlösungen. |
| E8 | Segment-Schlüssel wie in 7.3? | **Ja**, vorab festlegen, nicht nachträglich anpassen. |
| E9 | Kein Live-Lauf vor Stufe A? | **Ja.** Jeder frühere Live-Lauf erzeugt Ausspielungen, aus denen nie gelernt werden kann. |
| E10 | Wer überführt diesen Plan in Spezifikation 1.4? | Laut deinem Governance-Konzept ist Architektur Fable-Aufgabe. Alternativ überführe ich ihn direkt; die Entscheidungen E1 bis E9 brauche ich in beiden Fällen. |
