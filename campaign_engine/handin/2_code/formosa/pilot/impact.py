"""Expected NT$ impact of the pilot (Part 6, step F): per cell and in total, as a range over save rates, never one rate.

impact_table(cells, campaigns, register, page_one, cfg) -> 06_expected_impact.csv rows: per contacted cell the
    six-month-credit margin net of costs at save rates 0% and the decided scenarios (5%, 10%, 20%) and at the
    Part 4 low, base and high inputs (the same scenario ends as 04_goal1_retention.csv: p, the save rates, the call
    cost, the non-payment share), using economics.retention_value_per_contact_twd with the cell's contact cost
    (call or SMS) and offer (the Data boost in the boost arm, none in the care arm); held-back cells cost nothing
    and earn nothing. The win-back arm uses the engine's Part 4 values at the measured lift and its range. Campaign
    and pilot totals follow. The pilot's NT$ (the customers it treats in 90 days) and the full-scale annual value
    from Part 4 (04_page_one.csv) sit in separate, labelled columns and are never added.
"""
import pandas as pd

from formosa.analysis.common import r2
from formosa.engine import arms
from formosa.pilot import design
from formosa.sizing import economics
from formosa.sizing.goal1 import SCENARIOS

PILOT_HORIZON = "the pilot's 90 days: the customers it treats, a six-month credit each"
FULL_SCALE = "Part 4 full scale, per year (a run-rate of six-month credits); shown apart, never added to the pilot's NT$"
MEASURE = "margin net of costs"
TOTAL = "zz_pilot"
LEARN = {
    "care_only": "the save rate of a care contact on this channel against its held-back group",
    "care_boost": "whether the Data boost lifts the save rate enough to pay for it (against the care arm)",
    "held_back": "the base churn of flagged customers without contact: the comparison every arm needs",
    "contacted": "the caused share of win-back returns against the break-even caused share",
}


def _reg(register: pd.DataFrame) -> dict:
    out = {}
    for _, r in register.iterrows():
        out[r["id"]] = {end: pd.to_numeric(pd.Series([r[end]]), errors="coerce").iloc[0] for end in ("low", "base", "high")}
    return out


def _inputs(reg: dict, ends: dict, channel: str) -> dict:
    def get(id, default="base"):
        return float(reg[id][ends.get(id, default)])
    f = get("g1_contact_cost") if channel == "Outbound Call" else float(reg["g2_send_cost_sms"]["base"])
    return {"p": get("g1_p"), "tau": get("g1_tau"), "nonpayment": get("g1_nonpayment_share"), "s_care": get("g1_s_care"), "s_boost": get("g1_s_boost"),
            "f": f, "V": get("g1_kept_value_twd"), "d": float(reg["offer_cost_data_boost"]["base"])}


def _grid(cfg: dict) -> list:
    return [0.0] + [float(s) for s in cfg["assumptions"]["save_rate_scenarios"]]


def grid_columns(cfg: dict) -> list:
    return ["value_at_save_rate_%d_pct_twd" % int(round(100 * s)) for s in _grid(cfg)]


def impact_columns(cfg: dict) -> list:
    return (["campaign_id", "stratum", "eligibility", "arm", "contacted", "contact_cost_twd", "offer_cost_twd"] + grid_columns(cfg)
            + ["part4_low_twd", "part4_base_twd", "part4_high_twd", "expected_loss_at_low_twd", "what_we_learn", "payback", "full_scale_annual_part4_low_twd",
               "full_scale_annual_part4_base_twd", "full_scale_annual_part4_high_twd", "horizon", "measure", "basis", "note"])


def impact_table(cells: pd.DataFrame, campaigns: pd.DataFrame, register: pd.DataFrame, page_one: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    reg = _reg(register)
    grid = _grid(cfg)
    gcols = grid_columns(cfg)
    camps = design.pilot_campaigns(campaigns).set_index("campaign_id")
    goal_rows = {str(r["goal"]).split(":")[0]: r for _, r in page_one.iterrows()}
    rows = []
    for cid in sorted(camps.index, key=lambda c: (c.split("_")[0][:2], c)):
        camp = camps.loc[cid]
        sub = cells[cells["campaign_id"] == cid]
        camp_rows = []
        for _, c in sub.iterrows():
            contacted = float(c["contacted"])
            row = {"campaign_id": cid, "stratum": c["stratum"], "eligibility": c["eligibility"], "arm": c["arm"], "contacted": r2(contacted), "what_we_learn": LEARN.get(c["arm"], ""),
                   "payback": "", "full_scale_annual_part4_low_twd": float("nan"), "full_scale_annual_part4_base_twd": float("nan"), "full_scale_annual_part4_high_twd": float("nan"),
                   "horizon": PILOT_HORIZON, "measure": MEASURE}
            if camp["objective"] == "retention":
                base_in = _inputs(reg, SCENARIOS["base"], camp["channel"])
                d = base_in["d"] if c["arm"] == "care_boost" else 0.0
                f = base_in["f"] if c["arm"] != arms.HELD_BACK else 0.0
                row.update({"contact_cost_twd": r2(f), "offer_cost_twd": r2(d)})
                p_eff = economics.effective_leave_chance(base_in["p"], base_in["tau"], base_in["nonpayment"])
                for s, col in zip(grid, gcols):
                    row[col] = r2(contacted * economics.retention_value_per_contact_twd(p_eff, s, base_in["V"], d, f)) if c["arm"] != arms.HELD_BACK else 0.0
                for end in ("low", "base", "high"):
                    v = _inputs(reg, SCENARIOS[end], camp["channel"])
                    pe = economics.effective_leave_chance(v["p"], v["tau"], v["nonpayment"])
                    s = v["s_boost"] if c["arm"] == "care_boost" else v["s_care"]
                    fe = v["f"] if c["arm"] != arms.HELD_BACK else 0.0
                    row["part4_%s_twd" % end] = r2(contacted * economics.retention_value_per_contact_twd(pe, s, v["V"], d, fe)) if c["arm"] != arms.HELD_BACK else 0.0
                row["basis"] = "estimated: the Part 4 formula p_eff x s x (V - d) - f - (1 - p_eff) x d per contacted customer at the register's inputs (04_assumptions.csv); the save rate is unknown until the pilot"
                row["note"] = ("a message probably saves fewer than a call; Formosa has no evidence either way, so the same save-rate grid is shown" if c["stratum"] == "message" else
                               "the call stratum at the high call cost (every answered call becomes a conversation)")
                if c["arm"] == arms.HELD_BACK:
                    row["note"] = "held back: no contact, no offer, no cost; the comparison group (its forgone value is the pilot's price of knowing)"
            else:
                is_contacted = c["arm"] == "contacted"
                row.update({"contact_cost_twd": r2(float(camp["reserved_sends_twd"]) / float(camp["contacts"])) if is_contacted else 0.0,
                            "offer_cost_twd": r2(float(camp["reserved_offers_twd"]) / float(camp["offer_offered"])) if is_contacted else 0.0})
                for col in gcols:
                    row[col] = float("nan")
                for end in ("low", "base", "high"):
                    row["part4_%s_twd" % end] = r2(float(camp["expected_%s_twd" % end])) if is_contacted else 0.0  # the engine's value (05_campaigns.csv), never re-derived
                row["payback"] = camp["payback"] if is_contacted else ""
                row["basis"] = "estimated (a model on measured inputs): the pooled Comeback lift and its Newcombe range x margin x credited revenue per return, minus offer and send costs (05_campaigns.csv)"
                row["note"] = "win-back at the measured lift (base) and the ends of its range (low, high); the save-rate grid does not apply"
                if not is_contacted:
                    row["note"] = "held back (one in five): no send, no offer; the comparison group"
            row["expected_loss_at_low_twd"] = r2(min(0.0, row["part4_low_twd"]))
            camp_rows.append(row)
        rows.extend(camp_rows)
        total = _total(camp_rows, cid, camp["channel"], gcols)
        goal = goal_rows.get("Goal 1" if camp["objective"] == "retention" else "Goal 3")
        if goal is not None:
            total.update({"full_scale_annual_part4_low_twd": float(goal["low_twd"]), "full_scale_annual_part4_base_twd": float(goal["base_twd"]),
                          "full_scale_annual_part4_high_twd": float(goal["high_twd"])})
        total["what_we_learn"] = camp["what_we_learn"]
        total["payback"] = camp["payback"]
        rows.append(total)
    pilot = _total([r for r in rows if r["arm"] == "campaign total"], TOTAL, "all", gcols)
    pilot["what_we_learn"] = "the save rate of a care contact on two channels, whether the Data boost pays, and the caused share of win-back returns"
    rows.append(pilot)
    return pd.DataFrame(rows, columns=impact_columns(cfg))


def _total(rows: list, cid: str, channel: str, gcols: list) -> dict:
    out = {"campaign_id": cid, "stratum": "all" if cid == TOTAL else rows[0]["stratum"], "eligibility": "all", "arm": "campaign total" if cid != TOTAL else "pilot total",
           "contacted": r2(sum(r["contacted"] for r in rows)), "contact_cost_twd": float("nan"), "offer_cost_twd": float("nan"), "payback": "", "horizon": PILOT_HORIZON, "measure": MEASURE,
           "full_scale_annual_part4_low_twd": float("nan"), "full_scale_annual_part4_base_twd": float("nan"), "full_scale_annual_part4_high_twd": float("nan"),
           "basis": "the sum of the cells above", "note": "pilot NT$ only: the full-scale annual columns are Part 4's and are never added to these"}
    for col in gcols + ["part4_low_twd", "part4_base_twd", "part4_high_twd"]:
        values = [r[col] for r in rows if r[col] == r[col]]
        out[col] = r2(sum(values)) if values else float("nan")
    out["expected_loss_at_low_twd"] = r2(min(0.0, out["part4_low_twd"]))
    return out
