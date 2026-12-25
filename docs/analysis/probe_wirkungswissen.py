"""Probe: what actually drives method choice in the implemented pipeline?

Builds a synthetic population with deliberately varied histories, runs the real
Signal-Builder and decide_for_subject, and measures which inputs move the decision.
"""
from __future__ import annotations

import random
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path("/Users/johannesposcharnig/Desktop/Nudge Engine/Behavioral Recommender Engine")
sys.path.insert(0, str(ROOT))

from src.signal_builder import SignalBuilderConfig, build_signal_vector, build_peer_stats  # noqa: E402
from src.offer_catalog import load_merchants, load_offer_catalog  # noqa: E402
from src.governance_policy import load_governance_policy  # noqa: E402
from src.reward import decide_for_subject  # noqa: E402

AS_OF = datetime(2026, 10, 26, tzinfo=timezone.utc)
rng = random.Random(11)

policy = load_governance_policy(ROOT / "config/governance_policy.json")
merchants = load_merchants(ROOT / "config/merchants.json")
catalog = load_offer_catalog(ROOT / "config/offer_catalog.example.json", merchants=merchants,
                             governance_policy=policy, import_date=date(2026, 10, 26))
policy_dict = policy.as_dict() if hasattr(policy, "as_dict") else dict(policy.__dict__) if hasattr(policy, "__dict__") else policy

config = {
    "campaign_id": "probe", "target_category": "restaurant", "target_merchant_id": None,
    "target_behavior_type": "adoption", "holdout_ratio": 0.10,
    "allowed_methods": ["gain_frame", "timely_reminder", "progress_feedback", "default",
                        "social_proof", "transparency_explanation"],
    "decision_model": {"calibration_acknowledged": True},
    "no_action_baseline": None,
    "recommender": {"max_offers_per_subject": 3},
    "governance": {"manipulation_review_approved_methods": ["timely_reminder", "social_proof", "default"]},
    "governance_policy": policy_dict,
    "run_timestamp": "2026-10-26T00:00:00Z",
}

MERCHANTS = ["restaurant_mitte_01", "restaurant_kreuzberg_02"]


def ev(subject, kind, days_ago, **value):
    return {"subject_id": subject, "event_type": kind,
            "observed_at": (AS_OF - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z"),
            "value": value}


# Latent "receptiveness" per person per method: the thing the user asks about.
# It is drawn independently of every observable signal on purpose.
LATENT_METHODS = ["gain_frame", "timely_reminder", "progress_feedback", "transparency_explanation"]

people = []
for i in range(2000):
    sid = f"sub_{i:016x}"
    evs = [ev(sid, "deposit", rng.randint(1, 80), amount=rng.randint(20, 120))]
    freq = rng.choice([0, 0, 1, 2, 3, 5, 8])  # restaurant visits in 90 days
    home = rng.choice(MERCHANTS)
    for _ in range(freq):
        evs.append(ev(sid, "purchase", rng.randint(1, 89), merchant_id=home, category="restaurant", amount=30))
    for _ in range(rng.choice([0, 1, 3])):
        evs.append(ev(sid, "purchase", rng.randint(1, 89), merchant_id="kino_mitte_01", category="kino", amount=12))
    exposures = rng.choice([0, 0, 0, 1, 2, 4])  # most people: no prior contact (Runde 2 Nr. 10)
    for _ in range(exposures):
        d = rng.randint(15, 80)
        evs.append(ev(sid, "offer_received", d, offer_id="restaurant_mitte_5eur", merchant_id=home))
        if rng.random() < 0.3:
            evs.append(ev(sid, "offer_clicked", d - 1, offer_id="restaurant_mitte_5eur"))
    latent = {m: rng.random() for m in LATENT_METHODS}
    people.append({"sid": sid, "events": evs, "home": home, "freq": freq, "latent": latent})

scfg = SignalBuilderConfig(as_of=AS_OF.isoformat().replace("+00:00", "Z"), target_category="restaurant",
                           target_merchant_id=None)
first = [build_signal_vector(p["events"], config=scfg, peer_stats=None) for p in people]
peer = build_peer_stats([v.as_peer_row() for v in first], config=scfg)

decisions = []
for p in people:
    vec = build_signal_vector(p["events"], config=scfg, peer_stats=peer).as_row()
    row = {**vec, "subject_id": p["sid"], "consent": True, "vulnerability_flag": False,
           "channel_allowed": True, "experiment_group": "treatment"}
    # merchant-specific trust gap, as the batch runner would provide
    msig = {}
    for m in MERCHANTS:
        bought = any(e["event_type"] == "purchase" and e["value"].get("merchant_id") == m for e in p["events"])
        msig[m] = {"trust_gap_signal": 0.0 if bought else 1.0}
    row["merchant_signals"] = msig
    # mixed targeting: own merchant first (rank 1), the other merchant second (rank 2)
    order = [p["home"]] + [m for m in MERCHANTS if m != p["home"]]
    offer_for = {"restaurant_mitte_01": "restaurant_mitte_5eur", "restaurant_kreuzberg_02": "restaurant_kreuzberg_3eur"}
    row["offer_candidates"] = [{"offer_id": offer_for[m], "merchant_id": m, "merchant_rank": r + 1, "rank": r + 1,
                                "source": "own_history" if r == 0 else "personalized"} for r, m in enumerate(order)]
    d = decide_for_subject(row, catalog=catalog, config=config)
    decisions.append((p, row, d))

# ---------- Measurements ----------
print("N =", len(decisions))
sel = Counter(d["selected_action"] for _, _, d in decisions)
print("\n[1] Selected method distribution:", dict(sel.most_common()))

# Component variance across persons for the chosen (or best) active result
comp_vals = defaultdict(list)
for _, _, d in decisions:
    for o in d["offer_results"]:
        for r in o.get("ranking", []):
            af = r.get("action_fit") or {}
            for k, v in (af.get("components") or {}).items():
                comp_vals[k].append(v)
print("\n[2] action_fit components across all (person, offer, method) evaluations:")
for k, vals in sorted(comp_vals.items()):
    print(f"   {k:26s} distinct={len(set(vals)):4d} min={min(vals):.3f} max={max(vals):.3f} sd={statistics.pstdev(vals):.3f}")

# Does latent receptiveness explain anything? (it cannot, by construction, but quantify the miss)
match = sum(1 for p, _, d in decisions
            if d["selected_action"] in p["latent"]
            and d["selected_action"] == max(p["latent"], key=p["latent"].get))
active = sum(1 for _, _, d in decisions if d["selected_action"] != "no_action")
print(f"\n[3] Chosen method equals the person's truly most receptive method: {match}/{active} active decisions "
      f"(chance level with ~3 eligible methods ≈ 1/3)")

# What determines the chosen method? group by observable signals
by_bucket = defaultdict(Counter)
for p, row, d in decisions:
    bucket = (round(row.get("progress_made", 0), 1) >= 0.6, row.get("fatigue_signal", 0) > 0)
    by_bucket[bucket][d["selected_action"]] += 1
print("\n[4] Method by (progress_made>=0.6, fatigue>0):")
for b, c in sorted(by_bucket.items()):
    tot = sum(c.values())
    print(f"   progress_high={b[0]!s:5s} fatigue>0={b[1]!s:5s} n={tot:4d} ->", {k: f"{v/tot:.0%}" for k, v in c.most_common()})

# Relevance vs framing: how often is the selected offer NOT the person's own (rank-1) merchant?
not_top = sum(1 for p, _, d in decisions if d["selected_action"] != "no_action"
              and d.get("merchant_id") and d["merchant_id"] != p["home"])
print(f"\n[5] Active decisions where the selected offer is NOT the person's own merchant (rank 1): {not_top}/{active}")
# among them, people who visit their home merchant frequently
nt_freq = Counter(p["freq"] for p, _, d in decisions if d["selected_action"] != "no_action"
                  and d.get("merchant_id") and d["merchant_id"] != p["home"])
print("    by restaurant visit frequency of the person:", dict(sorted(nt_freq.items())))

# historical_response_fit specifically
hrf = comp_vals.get("historical_response_fit", [])
print(f"\n[6] historical_response_fit distinct values: {sorted(set(hrf))}")
