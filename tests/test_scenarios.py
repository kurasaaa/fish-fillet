"""Every simulated scenario from docs/TEST_AND_SIMULATION_PLAN.md (status: SIMULATED, not hardware-verified)."""
from pathlib import Path

import pytest

from fishline.sim.runner import run
from fishline.sim.scenarios import SCENARIOS

CFG = Path(__file__).resolve().parent.parent / "config" / "machine_config.example.toml"


@pytest.mark.parametrize("scn", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario(scn):
    r = run(scn, CFG)
    e = scn["expect"]
    bins = [b for _, b in r["bins"]]
    events = list(r["machine"].events.ring)
    ctx = f"\nstates={r['states']}\nfaults={r['faults']}\nbins={bins}\nlast events=" + \
          "\n".join(f"  {ev['time'][11:23]} {ev['status']:<20} {ev['component']}: {ev['msg']}" for ev in events[-25:])

    assert "JAM" not in bins, "fillet dropped while the chute was moving or unconfirmed" + ctx
    if "bins" in e:
        assert bins == e["bins"], ctx
    if "FRESH" in bins:
        assert "FRESH" in e.get("bins", []) + e.get("bins_contains", []), "unexpected FRESH" + ctx
    for b in e.get("bins_contains", []):
        assert b in bins, ctx
    for code in e.get("faults", []):
        assert code in r["faults"], f"expected {code}" + ctx
    for code in e.get("not_faults", []):
        assert code not in r["faults"], ctx
    if "final_state" in e:
        assert r["final_state"] == e["final_state"], ctx
    recs = r["records"]
    if "statuses" in e:
        assert [x["status"] for x in recs] == e["statuses"], ctx
    if "outcomes" in e:
        assert [x["outcome"] for x in recs] == e["outcomes"], ctx
    if "cnn_conf" in e:
        assert [x["cnn"]["confidence"] for x in recs] == e["cnn_conf"], ctx
        assert len({x["id"] for x in recs}) == len(recs)
    if "voc_samples" in e:
        assert recs[0]["voc"]["n_samples"] == e["voc_samples"] and recs[0]["voc"]["n_valid"] == e["voc_valid"], ctx
    if "discharge" in e:
        assert recs[0]["discharge"] == e["discharge"], ctx
    if "reason_contains" in e:
        assert any(e["reason_contains"] in s for s in recs[0]["reasons"]), ctx
    if "fault_mentions" in e:
        assert any(e["fault_mentions"] in (f["observed"] + f["component"]) for f in r["machine"].faults.history), ctx
    if "cmd_ok" in e:
        assert [ok for _, _, ok, _ in r["cmd_results"]] == e["cmd_ok"], f"{r['cmd_results']}" + ctx
    if e.get("belt_stopped_by_node"):
        assert r["world"].motor.hb_lost and r["world"].motor.belt == "STOP", ctx
    if e.get("no_belt_after_fault"):
        first = next(ev["n"] for ev in events if ev["status"] == "FAULT")
        assert not any(ev.get("command") == "BELT" and ev.get("target") == "FWD" and ev["n"] > first for ev in events), ctx
    # cross-cutting: every completed record carries one cycle id through all its data
    for rec in recs:
        if rec["status"] == "COMPLETE":
            assert rec["outcome"] in ("FRESH", "SPOILED", "REVIEW")
            assert rec["cnn"] is not None and rec["voc"] is not None
            assert rec["chute_feedback"] == "COMMAND_SENT_UNVERIFIED", ctx
