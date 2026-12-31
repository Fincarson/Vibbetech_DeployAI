"""What past campaigns really earned, with ranges (Part 6, step B). Reads the Part 3 tables; adds only the ranges.

ClusterBootstrap(rows, seed, resamples): a customer-cluster bootstrap of the held-back contact rows. Inside each
    campaign x group cell the clusters are the customers (sub_id); a row without a customer record is its own
    cluster. Each resample redraws every cell's clusters with replacement (numpy, seeded) and keeps, per campaign
    and group, the rows and conversions drawn. Point estimates use the actual rows with the Part 3 formulas, so
    they equal 03_campaign_lift.csv and 03_campaign_money.csv exactly; only the ranges are new.
    caused_share(campaign_ids) -> (point, low, high) in percent, 1 minus held-back rate over treated rate, pooled.
    caused_profit(campaign_ids, campaigns, margin) -> (point, low, high) NT$: sum over campaigns of margin x caused
    revenue minus spend, caused revenue = (treated rate minus held-back rate) x sent x revenue per conversion.
past_earned(held, campaigns, lift, money, acquisition, cfg) -> 06_past_earned.csv rows: all 68, window-complete
    sensitivity, by objective, by offer, Plan upgrade among eligible customers, and one credited-only line for
    paid acquisition (no held-back group).
pooling_check(held, lift) -> 06_pooling_check.csv: per pool the raw pooled lift, the campaign-stratified
    Mantel-Haenszel lift and Cochran's Q with its p-value (little power with 0 to 5 conversions per campaign).
harm_check(contact_harm) -> 06_harm_check.csv: churn within 90 days of a contact, treated against held back,
    difference with its Newcombe range, overall and by objective.
"""
import numpy as np
import pandas as pd
from scipy import stats as sp_stats

from formosa.analysis.campaigns import HOLDOUT, TREATMENT, eligible_masks
from formosa.analysis.common import CAUSED, CREDITED, mask, r2, r4
from formosa.analysis.stats import newcomb_diff_ci

PAST_COLUMNS = ["pool_kind", "pool", "campaigns", "rows_treated", "conv_treated", "rows_held", "conv_held", "rate_treated_pct", "rate_held_pct", "lift_points",
                "range_low", "range_high", "caused_share_pct", "caused_share_low_pct", "caused_share_high_pct", "spend_twd", "credited_revenue_twd", "caused_revenue_twd",
                "credited_profit_6m_twd", "caused_profit_6m_twd", "caused_profit_low_twd", "caused_profit_high_twd", "campaigns_losing_credited", "campaigns_losing_caused",
                "bootstrap_resamples", "basis", "note"]
POOL_COLUMNS = ["pool_kind", "pool", "campaigns", "campaigns_with_conversions", "raw_pooled_lift_points", "mh_lift_points", "cochran_q", "df", "p_value", "alike", "basis", "note"]
HARM_COLUMNS = ["objective", "rows_treated", "left_treated", "rows_held", "left_held", "rate_treated_pct", "rate_held_pct", "difference_points", "range_low", "range_high",
                "harm_detected", "basis", "note"]
WINDOW_COMPLETE_DATE = "2026-05-31"


class ClusterBootstrap:
    def __init__(self, rows: pd.DataFrame, seed: int, resamples: int):
        self.resamples = int(resamples)
        self.campaigns = sorted(rows["campaign_id"].unique().tolist())
        rng = np.random.default_rng(int(seed))
        in_file = mask(rows["in_customer_file"])
        cluster = np.where(in_file, rows["sub_id"].astype(str), "row:" + rows["contact_id"].astype(str))
        conv = rows["converted"].fillna(0).astype(int).to_numpy()
        self.point = {}   # (campaign, group) -> (rows, conversions)
        self.draws = {}   # (campaign, group) -> (rows (R,), conversions (R,))
        frame = pd.DataFrame({"campaign_id": rows["campaign_id"].to_numpy(), "group": rows["group"].to_numpy(), "cluster": cluster, "conv": conv})
        for (cid, group), cell in frame.groupby(["campaign_id", "group"], sort=True):
            per = cell.groupby("cluster", sort=True)["conv"].agg(["size", "sum"])
            sizes = per["size"].to_numpy(dtype=np.int64)
            convs = per["sum"].to_numpy(dtype=np.int64)
            m = len(per)
            self.point[(cid, group)] = (int(sizes.sum()), int(convs.sum()))
            idx = rng.integers(0, m, size=(self.resamples, m))
            self.draws[(cid, group)] = (sizes[idx].sum(axis=1), convs[idx].sum(axis=1))

    def _sum(self, ids, group, draws: bool):
        n = np.zeros(self.resamples) if draws else 0.0
        k = np.zeros(self.resamples) if draws else 0.0
        for cid in ids:
            key = (cid, group)
            if key not in self.point:
                continue
            a, b = self.draws[key] if draws else self.point[key]
            n = n + a
            k = k + b
        return n, k

    def _share(self, ids, draws: bool):
        nt, kt = self._sum(ids, TREATMENT, draws)
        nh, kh = self._sum(ids, HOLDOUT, draws)
        with np.errstate(divide="ignore", invalid="ignore"):
            rt = np.where(nt > 0, kt / np.maximum(nt, 1), np.nan)
            rh = np.where(nh > 0, kh / np.maximum(nh, 1), np.nan)
            share = 100.0 * (1.0 - rh / rt)
        return share

    def caused_share(self, ids) -> tuple:
        point = float(self._share(ids, False))
        draws = self._share(ids, True)
        return point, float(np.nanpercentile(draws, 2.5)), float(np.nanpercentile(draws, 97.5))

    def _profit(self, ids, campaigns: pd.DataFrame, margin: float, draws: bool):
        camp = campaigns.set_index("campaign_id")
        total = np.zeros(self.resamples) if draws else 0.0
        for cid in ids:
            if (cid, TREATMENT) not in self.point:
                continue
            nt, kt = self.draws[(cid, TREATMENT)] if draws else self.point[(cid, TREATMENT)]
            nh, kh = self.draws[(cid, HOLDOUT)] if draws else self.point.get((cid, HOLDOUT), (0, 0))
            sent = float(camp.loc[cid, "sent"]) if pd.notna(camp.loc[cid, "sent"]) else 0.0
            conversions = float(camp.loc[cid, "conversions"]) if pd.notna(camp.loc[cid, "conversions"]) else 0.0
            revenue = float(camp.loc[cid, "revenue_twd"])
            spend = float(camp.loc[cid, "spend_twd"])
            with np.errstate(divide="ignore", invalid="ignore"):
                rate_t = np.where(np.asarray(nt) > 0, np.asarray(kt) / np.maximum(np.asarray(nt), 1), 0.0)
                rate_h = np.where(np.asarray(nh) > 0, np.asarray(kh) / np.maximum(np.asarray(nh), 1), 0.0)
            caused_rev = (rate_t - rate_h) * sent * (revenue / conversions if conversions else 0.0)
            total = total + (margin * caused_rev - spend)
        return total

    def caused_profit(self, ids, campaigns: pd.DataFrame, margin: float) -> tuple:
        point = float(self._profit(ids, campaigns, margin, False))
        draws = self._profit(ids, campaigns, margin, True)
        return point, float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))

    def losing(self, ids, campaigns: pd.DataFrame, margin: float) -> int:
        return int(sum(float(self._profit([cid], campaigns, margin, False)) < 0 for cid in ids if (cid, TREATMENT) in self.point))


def _lift_row(lift: pd.DataFrame, kind: str, pool: str):
    row = lift[(lift["pool_kind"] == kind) & (lift["pool"] == pool)]
    return row.iloc[0] if len(row) else None


def _money_row(money: pd.DataFrame, kind: str, group: str):
    row = money[(money["group_kind"] == kind) & (money["group"] == group)]
    return row.iloc[0] if len(row) else None


def past_earned(held: pd.DataFrame, campaigns: pd.DataFrame, lift: pd.DataFrame, money: pd.DataFrame, acquisition: pd.DataFrame, cfg: dict) -> tuple:
    """(06_past_earned rows as a DataFrame, {"all": ClusterBootstrap, ...}) ."""
    seed = int(cfg["run"]["seed"])
    resamples = int(cfg["pilot"]["bootstrap_resamples"])
    margin = float(cfg["facts"]["margin"]["value"])
    boots = {"all": ClusterBootstrap(held, seed, resamples)}
    complete = held[mask(held["window_complete"])]
    boots["window_complete"] = ClusterBootstrap(complete, seed + 1, resamples)
    eligible = held[eligible_masks(held)["Plan upgrade among eligible customers"]]
    boots["eligible"] = ClusterBootstrap(eligible, seed + 2, resamples)
    by_objective = {k: sorted(v["campaign_id"].unique().tolist()) for k, v in held.groupby("objective")}
    by_offer = {k: sorted(v["campaign_id"].unique().tolist()) for k, v in held.groupby("offer_id")}
    rows = []

    def add(kind, pool, ids, boot, lift_kind, lift_pool, money_kind=None, money_group=None, note=""):
        lr = _lift_row(lift, lift_kind, lift_pool)
        share, s_low, s_high = boot.caused_share(ids)
        row = {"pool_kind": kind, "pool": pool, "campaigns": len(ids), "bootstrap_resamples": resamples, "basis": CAUSED,
               "caused_share_pct": r2(share), "caused_share_low_pct": r2(s_low), "caused_share_high_pct": r2(s_high)}
        if lr is not None:
            row.update({c: lr[c] for c in ("rows_treated", "conv_treated", "rows_held", "conv_held", "rate_treated_pct", "rate_held_pct", "lift_points", "range_low", "range_high")})
            if abs(float(lr["caused_share_pct"]) - share) > 0.011:
                raise ValueError("bootstrap point estimate %.4f differs from 03_campaign_lift.csv %.4f for %s" % (share, float(lr["caused_share_pct"]), pool))
            row["caused_share_pct"] = float(lr["caused_share_pct"])
        mr = _money_row(money, money_kind, money_group) if money_kind else None
        if mr is not None:
            profit, p_low, p_high = boot.caused_profit(ids, campaigns, margin)
            if abs(profit - float(mr["caused_profit_6m_twd"])) > 1.0:
                raise ValueError("bootstrap caused profit %.0f differs from 03_campaign_money.csv %s for %s" % (profit, mr["caused_profit_6m_twd"], pool))
            row.update({"spend_twd": int(mr["spend_twd"]), "credited_revenue_twd": int(mr["credited_revenue_twd"]), "caused_revenue_twd": int(mr["caused_revenue_twd"]),
                        "credited_profit_6m_twd": int(mr["credited_profit_6m_twd"]), "caused_profit_6m_twd": int(mr["caused_profit_6m_twd"]),
                        "caused_profit_low_twd": int(round(p_low)), "caused_profit_high_twd": int(round(p_high)),
                        "campaigns_losing_credited": int(mr["campaigns_losing_credited"]), "campaigns_losing_caused": int(mr["campaigns_losing_caused"])})
        row["note"] = note or "point estimates are the Part 3 figures (03_campaign_lift.csv, 03_campaign_money.csv); the ranges are new: Newcombe for the lift, a customer-cluster bootstrap for the caused share and profit"
        rows.append(row)

    all_ids = boots["all"].campaigns
    add("all", "all held-back campaigns", all_ids, boots["all"], "all", "all held-back campaigns", "total", "all held-back campaigns")
    add("sensitivity", "window complete only", boots["window_complete"].campaigns, boots["window_complete"], "all", "window complete only",
        note="rows contacted on or before %s (finished tracking windows); money not split by window" % WINDOW_COMPLETE_DATE)
    for objective, ids in sorted(by_objective.items()):
        add("objective", objective, ids, boots["all"], "objective", objective, "objective", objective)
    for offer, ids in sorted(by_offer.items()):
        add("offer", offer, ids, boots["all"], "offer", offer, "offer", offer)
    add("eligible", "Plan upgrade among eligible customers", boots["eligible"].campaigns, boots["eligible"], "eligible", "Plan upgrade among eligible customers",
        note="customer in file, current postpaid_basic or converted; the rest of the takers received the discount for an upgrade they would have made")
    total = acquisition[acquisition["channel"].isin(["all paid", "all"])] if len(acquisition) else acquisition
    paid = acquisition[~acquisition["channel"].isin(["hypothesis", "all paid", "all"])]
    if len(paid):
        spend = int(pd.to_numeric(paid["spend_twd"], errors="coerce").sum()) if not len(total) else int(total.iloc[0]["spend_twd"])
        revenue = int(pd.to_numeric(paid["credited_revenue_twd"], errors="coerce").sum()) if not len(total) else int(total.iloc[0]["credited_revenue_twd"])
        rows.append({"pool_kind": "paid", "pool": "paid acquisition (no held-back group)", "campaigns": int(pd.to_numeric(paid["campaigns"], errors="coerce").sum()),
                     "spend_twd": spend, "credited_revenue_twd": revenue, "credited_profit_6m_twd": int(round(margin * revenue - spend)), "bootstrap_resamples": 0, "basis": CREDITED,
                     "note": "credited only (campaign tool, no control group), so it is never in what past campaigns really earned; the Google Search held-back test (B4) is how it gets measured"})
    return pd.DataFrame(rows, columns=PAST_COLUMNS), boots


def mantel_haenszel(cells: pd.DataFrame) -> dict:
    """cells: one row per campaign with n_t, k_t, n_h, k_h. Returns the MH risk difference (points), Cochran's Q, df, p, campaigns used."""
    n_t, k_t, n_h, k_h = (cells[c].to_numpy(dtype=float) for c in ("n_t", "k_t", "n_h", "k_h"))
    ok = (n_t > 0) & (n_h > 0)
    n_t, k_t, n_h, k_h = n_t[ok], k_t[ok], n_h[ok], k_h[ok]
    d = k_t / n_t - k_h / n_h
    w = n_t * n_h / (n_t + n_h)
    rd = float((w * d).sum() / w.sum()) if w.sum() else float("nan")
    pooled = (k_t + k_h) / (n_t + n_h)
    var = pooled * (1 - pooled) * (1 / n_t + 1 / n_h)
    use = var > 0  # a campaign with no conversion in either group carries no information on heterogeneity
    q = float(((d[use] - rd) ** 2 / var[use]).sum()) if use.any() else float("nan")
    df = int(use.sum()) - 1
    p = float(sp_stats.chi2.sf(q, df)) if df > 0 and q == q else float("nan")
    return {"mh_points": 100 * rd, "q": q, "df": df, "p": p, "campaigns_with_conversions": int(use.sum())}


def pooling_check(held: pd.DataFrame, lift: pd.DataFrame) -> pd.DataFrame:
    conv = held["converted"].fillna(0).astype(int)
    per = held.assign(conv=conv).groupby(["campaign_id", "objective", "offer_id", "group"])["conv"].agg(["size", "sum"]).reset_index()
    cells = per.pivot_table(index=["campaign_id", "objective", "offer_id"], columns="group", values=["size", "sum"], fill_value=0)
    cells.columns = ["%s_%s" % (a, b) for a, b in cells.columns]
    cells = cells.rename(columns={"size_treatment": "n_t", "sum_treatment": "k_t", "size_holdout": "n_h", "sum_holdout": "k_h"}).reset_index()
    rows = []

    def add(kind, pool, sub, lift_kind, lift_pool):
        lr = _lift_row(lift, lift_kind, lift_pool)
        mh = mantel_haenszel(sub)
        rows.append({"pool_kind": kind, "pool": pool, "campaigns": len(sub), "campaigns_with_conversions": mh["campaigns_with_conversions"],
                     "raw_pooled_lift_points": float(lr["lift_points"]) if lr is not None else float("nan"), "mh_lift_points": r4(mh["mh_points"]),
                     "cochran_q": r4(mh["q"]), "df": mh["df"], "p_value": r4(mh["p"]), "alike": bool(mh["p"] >= 0.05) if mh["p"] == mh["p"] else pd.NA, "basis": CAUSED,
                     "note": "raw = treated minus held-back rate over all rows; MH = campaign-stratified risk difference (weights n_t n_h / (n_t + n_h)); Q tests whether the "
                             "campaign differences are alike (variance at each campaign's pooled rate; campaigns with no conversion in either group excluded). With 0 to 5 "
                             "conversions per campaign the test has little power: a high p-value means not shown different, not shown alike"})

    add("all", "all held-back campaigns", cells, "all", "all held-back campaigns")
    for objective, sub in cells.groupby("objective", sort=True):
        add("objective", objective, sub, "objective", objective)
    for offer, sub in cells.groupby("offer_id", sort=True):
        add("offer", offer, sub, "offer", offer)
    return pd.DataFrame(rows, columns=POOL_COLUMNS)


def harm_check(contact_harm: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for objective in ["all"] + sorted(o for o in contact_harm["objective"].unique() if o != "all"):
        t = contact_harm[(contact_harm["objective"] == objective) & (contact_harm["group"] == TREATMENT)]
        h = contact_harm[(contact_harm["objective"] == objective) & (contact_harm["group"] == HOLDOUT)]
        if not len(t) or not len(h):
            continue
        nt, kt, nh, kh = int(t.iloc[0]["rows"]), int(t.iloc[0]["left_within_90_days"]), int(h.iloc[0]["rows"]), int(h.iloc[0]["left_within_90_days"])
        low, high = newcomb_diff_ci(kt, nt, kh, nh)
        rt = 100.0 * kt / nt if nt else float("nan")
        rh = 100.0 * kh / nh if nh else float("nan")
        rows.append({"objective": objective, "rows_treated": nt, "left_treated": kt, "rows_held": nh, "left_held": kh, "rate_treated_pct": r2(rt), "rate_held_pct": r2(rh),
                     "difference_points": r2(rt - rh), "range_low": r2(low), "range_high": r2(high), "harm_detected": bool(low > 0) if low == low else pd.NA, "basis": CAUSED,
                     "note": "churn 0 to 89 days after a contact made 2026-01-01 to 2026-04-30 in the held-back campaigns (03_contact_harm.csv); difference = treated minus held back, "
                             "Newcombe 95%% range; no harm detected means the range includes zero, and a rise up to the range's high end cannot be ruled out"})
    return pd.DataFrame(rows, columns=HARM_COLUMNS)
