
# Fable Session Kickoff Prompt

Copy the text below as the first message to Fable, with
`FABLE_HANDOVER_BRIEFING.md` and `RECOMMENDER_ARCHITECTURE_CONCEPT.md`
attached (or pasted in full before this prompt). Both files live in
`docs/` of the Nudge Engine repo.

---

Du bist für die Architektur-Konzeption und die wissenschaftliche Prüfung
dieses Systems zuständig, nicht für die Implementierung. Die Umsetzung
übernimmt danach ein günstigeres Modell (Sonnet/Codex) — dein Ergebnis muss
also so präzise und vollständig sein, dass dieses Modell es ohne eigene
architektonische Entscheidungen umsetzen kann.

**Kontext:** Ich lege dir zwei Dokumente vor:

1. `FABLE_HANDOVER_BRIEFING.md` — Ist-Zustand des Codes (Pipeline, V2-Layer,
   bereits bestehende Gorse-Anschlussstelle im Code, bekannte Blocker wie
   `MAX_POLICY_ROWS = 25`), Ergebnisse eines ersten Formel-Audits
   (welche Mechanismen bereits mit Primärquellen zitiert sind, wo die
   numerischen Gewichte trotzdem unkalibrierte Expertenschätzungen bleiben,
   ein konkreter statistischer Fund zu `ab_mean_difference_ci`), und eine
   Liste offener Entscheidungen.
2. `RECOMMENDER_ARCHITECTURE_CONCEPT.md` — mein eigenes Konzeptpapier zur
   Zwei-Schichten-Architektur (Gorse als Vorfilter-/Targeting-Layer,
   bestehende Nudge Engine als Framing-Layer), inkl. Modell-Governance-
   Zuordnung und offener Fragen.

**Was ich von dir will, in dieser Reihenfolge:**

1. **Diagnose statt Neubau.** Bewerte die bestehende Architektur und
   Mathematik so, wie sie im Code tatsächlich existiert (nicht wie sie in
   der Spezifikation idealerweise aussehen sollte). Wo weicht der
   tatsächliche Code von `MATHEMATICAL_DECISION_MODEL_V2.md` ab, und ist
   das ein Problem oder akzeptabel für den aktuellen Stand?

2. **Formel-Prüfung.** Geh jede im Audit genannte Formel durch, bei der ein
   `mechanism_citations`-Eintrag existiert: Stimmt das Zitat tatsächlich zu
   dem Effekt, der im Code behauptet wird? Ist die konkrete lineare
   Gewichtung (z. B. `0.75 * friction_signal + 0.10 * resistance_signal`)
   eine vertretbare Übersetzung des zitierten Effekts, oder schlägst du
   eine andere Gewichtung/Struktur vor? Wo keine Studie eine Zahl
   hergibt, sag das explizit — erfinde keine Scheingenauigkeit.

3. **Gorse-Framing-Vertrag festlegen.** Entscheide konkret: Wie sieht die
   Schnittstelle zwischen Gorse-Output und
   `reward.py::rank_actions_for_person(person, actions=...)` aus? Feldname,
   pro Zeile statt global (aktuell ist `config.get("actions")` eine
   einzige Liste für den ganzen Lauf — das muss pro Kunde werden), Verhalten
   bei leerer Kandidatenmenge, PII-Grenze (Gorse sieht nur `subject_id`).

4. **Requirements & Akzeptanzkriterien.** Definiere messbare
   Akzeptanzkriterien für "die kombinierte Recommender+Framing-Architektur
   funktioniert korrekt" — orientiert an dem, was in `PRODUCT_VISION_V2.md`
   bereits als Erfolgskriterien für V2 steht, aber erweitert um die
   Gorse-Integration.

5. **Baureihenfolge.** In welcher Reihenfolge sollte das umgesetzt werden,
   damit jeder Schritt für sich testbar ist (z. B. `MAX_POLICY_ROWS`-Fix
   vor Gorse-Anbindung, oder parallel möglich)?

6. **Offene Fragen aus beiden Dokumenten klären oder an mich zurückgeben.**
   Wenn eine Frage nur ich beantworten kann (z. B. Datenvolumen pro Kunde,
   ob Kundendaten/Coupon-Katalog schon strukturiert vorliegen, ob Framing
   wirklich pro Person variieren soll), stell sie mir explizit, statt sie
   stillschweigend anzunehmen.

**Liefere am Ende ein einziges, in sich geschlossenes
Architektur-Spezifikationsdokument** (Requirements, Akzeptanzkriterien,
Schnittstellenverträge, Bauplan, geprüfte/korrigierte Formeln), das ich
anschließend einem günstigeren Modell zur Umsetzung übergeben kann, ohne
dass dieses noch eigene Architekturentscheidungen treffen muss.
