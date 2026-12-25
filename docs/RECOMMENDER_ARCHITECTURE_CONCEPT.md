# Nudge Engine → Recommender Engine: Architektur- und Modell-Governance-Konzept

> Status: Konzeptpapier von Johannes, noch nicht von Fable geprüft oder
> freigegeben. Dient als Eingangsdokument für die Fable-Konzeptionssession
> (siehe [`FABLE_HANDOVER_BRIEFING.md`](./FABLE_HANDOVER_BRIEFING.md)).

## Ausgangslage

Die bestehende Nudge Engine wurde ursprünglich für folgende Fragestellung gebaut:
**Wie finde ich für eine Person X die passende verhaltensökonomische Intervention?**

Architektur der bestehenden Nudge Engine (drei Schichten):
1. **Datenanalyse:** Kundendaten der Person werden analysiert
2. **Mathematischer Vergleich:** Verhaltensökonomische Interventionen (hinterlegt, basierend auf wissenschaftlichen Studien) werden mathematisch gegenübergestellt
3. **Finale Auswahl + Prüfung:** Ein Agent wählt anhand der Faktoren die beste Intervention aus und prüft das Ergebnis zusätzlich statistisch

Größtenteils regelbasierte Berechnungen (feste Mathematik/Logik), an einzelnen Stellen ergänzt durch KI-Agents.

## Neue Anforderung

Ein Stakeholder möchte das System nicht nur für Einzelfälle, sondern für **100.000 Kunden** nutzbar machen:
- Welcher Kunde bekommt welchen Coupon / welches Angebot?
- Wie soll das Angebot konkret ausgespielt werden?
- Manuelle Auswertung ist bei dieser Menge nicht praktikabel → Automatisierung über Agents nötig

Das wirft die Frage auf: Ist das noch dieselbe Nudge Engine, oder wird daraus eine **Recommender Engine**?

## Lösungsansatz: Zwei-Schichten-Architektur

Die Nudge Engine und die neue Anforderung schließen sich nicht aus — es sind zwei unterschiedliche Fragen, die hintereinandergeschaltet werden:

| Schicht | Frage | Aufgabe | Tool/Ansatz |
|---|---|---|---|
| **Input-/Recommender-Layer** | **Wer?** | Aus 100.000 Kunden + Coupon-Katalog die grob passenden Kandidaten pro Kunde vorfiltern | **Gorse** (Open Source) |
| **Nudge-/Framing-Layer** | **Wie?** | Aus der vorgefilterten Kandidatenmenge die verhaltensökonomisch wirksamste Option wählen + Formulierung/Ansprache optimieren | Bestehende Nudge Engine (weiterentwickelt) |

**Kernidee:** Die bestehende Nudge Engine wird nicht ersetzt, sondern als verhaltensökonomischer Layer *in* die größere Recommender-Architektur eingebettet. Sie arbeitet dann nicht mehr auf allen verfügbaren Interventionen für einen Einzelfall, sondern auf einer bereits vorgefilterten, kleineren Kandidatenmenge pro Kunde — das hält sie bei 100.000 Kunden performant und bezahlbar.

Wahrscheinlich korrekter ist der Begriff **Framing Engine** statt Nudge Engine, da die eigentliche Leistung nicht das Targeting (wer bekommt was), sondern das Framing (wie wird es angesprochen/formuliert) ist. Diese Kombination aus 1) richtiges Angebot finden und 2) die Ansprache verhaltensökonomisch optimal verpacken ist der eigentliche Wertbeitrag — Punkt 1 allein ist mittlerweile Commodity (dafür gibt es fertige Open-Source-Tools).

## Baustein: Gorse (Open Source Recommender)

- **Was es ist:** Open-Source-Recommender-Engine-System (Go), unterstützt klassische und LLM-basierte Rankingverfahren
- **Funktionsprinzip:** Import von drei Datentypen — Nutzer (Kunden), Items (Coupons/Angebote), Interaktionsdaten (wer hat wann was gekauft/eingelöst) → System trainiert automatisch Modelle für personalisierte Empfehlungen
- **Wie Zuordnung entsteht:** Über Labels/Tags, die Items (z. B. "Freizeit", "Kino", "Unterhaltung") und über Kundenverhalten/-interaktionen mitgegeben werden müssen — das System "weiß" nichts von sich aus, es erkennt nur Muster in den Daten, die man ihm gibt
- **Technischer Zugriff:** Läuft als Hintergrunddienst/Server; Daten werden nicht manuell in einer Oberfläche eingetragen, sondern über eine Programmierschnittstelle (API) durch eigenen Code (z. B. aus Codex heraus) automatisiert eingespielt. Es gibt zusätzlich ein Dashboard zum Betrachten von Daten/Empfehlungen, aber nicht zum manuellen Anlegen.
- **Praxisbeispiel (Kino-Gutschein-Szenario):** Ein Kino-Unternehmen möchte Vielgängern einen 3-Euro-Popcorn-Gutschein anbieten → Gutschein wird als neues Item mit Labels wie "Kino", "Freizeit", "Popcorn" angelegt, bestehende Kundendaten mit ähnlichen Kategorien-Bezügen werden verknüpft → Codex übersetzt die fachliche Anforderung in den technischen Umsetzungscode, der Gorse entsprechend ansteuert
- **Einordnung:** Kostenlos, selbst hostbar, keine Lizenzkosten — deckt genau die Vorfilterungs-/Targeting-Schicht ab, die vorher gefehlt hat

## Offener kritischer Punkt: Mathematische Validität der Nudge-Engine-Formeln

- Die verhaltensökonomische Mathematik der bestehenden Nudge Engine wurde anhand wissenschaftlicher Studien erstellt
- Inhaltliche Logik kann von Johannes selbst eingeordnet werden (Hintergrund in verhaltensökonomischer Beratung) — Plausibilität der Ergebnisse ist prüfbar
- Reine mathematische/technische Korrektheit der Herleitung ist schwer selbst zu verifizieren, kein Zugang zu fachlicher Zweitmeinung (z. B. Statistiker) vorhanden
- **Vorgehen:** Fable prüft Schritt für Schritt jede Formel gegen die zitierte Originalstudie und erklärt die mathematische Herleitung in verständlicher Form → Johannes bewertet anschließend mit seinem inhaltlichen Fachwissen, ob das Ergebnis plausibel ist
- Zusätzlich sinnvoll: Formeln an bekannten Testfällen mit grob einschätzbarem Erwartungswert durchrechnen lassen (Sanity-Check)

> Ein erster, von Claude durchgeführter Durchgang dieser Prüfung liegt
> bereits vor: [`FORMULA_AUDIT_FABLE_BRIEFING.md`](./FORMULA_AUDIT_FABLE_BRIEFING.md).
> Das ersetzt nicht die Fable-Prüfung, sondern ist deren Ausgangsmaterial.

## Modell-Governance

Zwei getrennte Ebenen:

1. **Entwicklungsebene** (einmalig, manuell durch Johannes gesteuert): Mit welchem Modell wird die Architektur entworfen und der Code geschrieben
2. **Laufzeit-Governance** (fest im System verankert): Welcher Pipeline-Schritt ruft automatisch welches Modell auf, wenn das System live 100.000 Kunden verarbeitet

### Modellzuordnung nach Aufgabe

| Aufgabe | Modell | Begründung |
|---|---|---|
| **Architektur/Konzeption:** Requirements schärfen, Akzeptanzkriterien definieren, Bausteinreihenfolge festlegen, Modell-Governance mitdefinieren, bestehende Engine diagnostizieren (Redesign, nicht Neubau) | **Fable** | Stärkstes Modell bei mehrstufigem, tiefem Schlussfolgern über komplexen bestehenden Kontext; einmalige, aber folgenreiche Entscheidung — Fehler hier sind später teuer |
| **Prüfung der verhaltensökonomischen Formeln gegen wissenschaftliche Studien** | **Fable** | Gleiche Begründung: hohe Fehlerkosten bei fehlerhafter Mathematik, die auf 100.000 Kunden angewendet wird |
| **Implementierung der Architektur (Codex)** | **Sonnet** (bzw. Codex-Modell) | Nahe an Opus-Niveau bei Coding, aber deutlich günstiger/schneller — reicht für die meisten Alltags-Coding-Aufgaben |
| **Finale Prüfung nach Implementierung** (vor Livegang) | **Fable** | Erkennt subtile Bruchstellen zwischen Architektur-Konzeption und tatsächlicher Umsetzung — letzte Sicherheitsstufe vor 100.000 Kunden im Feld |
| **Vorfilterungs-Layer (Gorse-Ansteuerung, Massenklassifikation)** | **Haiku** | Strukturierte, repetitive Aufgabe auf großer Menge, geringe Einzelfall-Komplexität, günstig/schnell |
| **Framing-/Nudge-Layer im Livebetrieb** (finale Auswahl + statistische Prüfung pro Kunde, aber auf vorgefilterter kleiner Kandidatenmenge) | **Sonnet** | Braucht echtes Abwägen/Urteilsvermögen, aber nicht das Fable-Niveau — durch Vorfilterung bleibt der Aufwand pro Kunde überschaubar |

### Kosteneinschätzung (Fable-Nutzung, Stand der Recherche)

- Fable 5.1: $10 / Mio. Input-Token, $50 / Mio. Output-Token
- Sonnet 5: $2 / Mio. Input-Token, $10 / Mio. Output-Token
- Eine ausführliche Architektur-Diagnose-Session mit Fable (~100.000 Token Input, ~10.000 Token Output) liegt bei deutlich unter 5 Euro
- Auch mit mehreren Iterationsrunden (3–4x) realistisch bei 20–30 Euro für die gesamte Architektur-Neukonzeption
- Ernsthaftes Kostenrisiko entsteht erst bei dauerhaftem Fable-Einsatz im Hochvolumen-Livebetrieb — genau das ist hier durch die Aufgabenteilung (Fable nur für Konzeption/Prüfung, nicht Laufzeit) nicht vorgesehen

## Arbeitspakete

1. **Setup:** Fable-Zugang einrichten, mit Codex verbinden
2. **Konzeption & Prüfung durch Fable:**
   - Vollständigen Kontext übergeben (bestehender Nudge-Engine-Code, verhaltensökonomische Mathematik inkl. Studienbezug, Gorse-Code)
   - Requirements, Akzeptanzkriterien und Aufbaureihenfolge definieren lassen
   - Klären, wie Recommender-Layer (Gorse) und Framing-Layer (Nudge Engine) zusammenspielen sollen
   - Bestehenden Nudge-Engine-Code sowie die mathematischen Formeln gegen die zugrunde liegenden Studien prüfen lassen
3. **Umsetzung & Test:** Gorse einspielen, mit einem weiteren Modell (voraussichtlich Sonnet) verbinden und testen

## Offene Fragen für die nächsten Schritte

- Wie viele Datenpunkte/wie viel Text müssen pro Kunde in einem Durchlauf verarbeitet werden? (relevant für Kosteneinschätzung des Livebetriebs)
- Liegen die Kundendaten und der Coupon-/Angebotskatalog bereits strukturiert und kategorisiert vor, oder ist das noch Vorarbeit?
- Soll die Ansprache/Formulierung (Framing) tatsächlich pro Person variieren, oder geht es dem aktuellen Auftraggeber vorerst nur um die richtige Angebotszuordnung (Targeting)?
