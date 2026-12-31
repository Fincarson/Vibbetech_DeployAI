"""clean_campaigns(raw, ctx) -> campaigns table; clean_copy(raw, campaigns, ctx) -> copy table.

campaigns input (text): campaign_id, month, objective, target_segment, channel, channel_type, offer, spend_twd,
  media_twd, messaging_twd, offer_twd, creative_twd, sent, reach, clicks, conversions, revenue_twd,
  launched_days_after_brief, impressions, holdout_pct.
campaigns output: every input column (trimmed; numbers Int64; blank-by-design cells stay blank) plus offer_id,
  offer_allowed, offer_rule_note, target_segment_quality, spend_identity_ok, blank_pattern_ok, send_cost_ok,
  holdout_expected. The stage adds tracking_incomplete once the contacts are clean.
copy input (text): campaign_id, headline, body, cta.
copy output: the four columns trimmed plus has_full_footer, has_short_footer, sample_message_file,
  sample_message_ok (the file in sample_messages whose suffix matches the campaign's channel).
Facts the stage reads: campaigns.* and copy.* in ctx.evidence.facts (call cost fit, segment counts, mismatches).
"""
import numpy as np
import pandas as pd

from formosa.cleaning import rules
from formosa.cleaning.evidence import evidence
from formosa.cleaning.labels import map_labels
from formosa.cleaning.numbers import to_int64
from formosa.cleaning.text import dedupe_exact, id_pattern_ok, resolve_key_conflicts, trim_frame
from formosa.paths import SAMPLE_MESSAGES_DIR

TABLE = "campaigns"
COPY_TABLE = "campaign_copy"
LABEL_COLUMNS = ["channel", "channel_type", "objective"]
ADDED_COLUMNS = ["offer_id", "offer_allowed", "offer_rule_note", "target_segment_quality", "spend_identity_ok",
                 "blank_pattern_ok", "send_cost_ok", "holdout_expected"]
QUALITY_MISSING, QUALITY_VAGUE, QUALITY_STATED = "missing", "vague", "stated"
MONTH_PATTERN = r"\d{4}-\d{2}"


def _normalise(raw, ctx, table, key, label_columns):
    """Trim, map labels, dedupe, resolve key conflicts, check the id pattern. Shared by both tables."""
    ev = evidence(ctx)
    n_raw = len(raw)
    trimmed, changed = trim_frame(raw)
    ctx.record_step(table, "trim whitespace", "strip leading and trailing spaces in every text cell",
                    rules.data_sheet("expect duplicates, mixed formats, missing values and coded values"), "fix",
                    n_raw, n_raw, cells_changed=sum(changed.values()), guarded_by="test_labels.py",
                    note="; ".join("%s %d" % kv for kv in sorted(changed.items())) or "no padded cells")
    ev.facts[table + ".padded_cells"] = dict(changed)
    norm = trimmed.copy()
    unexpected_counts = {}
    for col in label_columns:
        clean, unexpected, _ = map_labels(trimmed[col], col)
        norm[col] = clean
        unexpected_counts[col] = int(unexpected.sum())
        if unexpected.any():
            ctx.logger.warning("Warning: %s.%s has %d values outside the data sheet list, kept as given: %s",
                               table, col, int(unexpected.sum()), sorted(clean[unexpected].unique())[:5])
    if label_columns:
        ctx.record_step(table, "map labels", "trimmed spelling to the data sheet value; values outside the list are "
                        "kept and flagged", rules.data_sheet("Where it ran: `SMS`, `LINE`, `Email`, `App Push`, "
                                                              "`Outbound Call` (Formosa's own channels); `Meta Ads`, "
                                                              "`Google Search`, `LINE Ads`, `Retail Promotion` (paid)"),
                        "flag", n_raw, n_raw, cells_changed=sum(unexpected_counts.values()), guarded_by="test_labels.py",
                        note="unexpected values: " + "; ".join("%s %d" % kv for kv in sorted(unexpected_counts.items())))
    ev.facts[table + ".unexpected_labels"] = unexpected_counts
    deduped, removed = dedupe_exact(norm)
    ctx.record_step(table, "drop exact duplicates", "rows equal in every column after trimming; the first copy "
                    "stays", rules.data_sheet("expect duplicates"), "drop", n_raw, len(deduped),
                    guarded_by="test_clean_known_answers.py")
    ev.facts[table + ".duplicates_removed"] = removed
    rows, set_aside = resolve_key_conflicts(deduped, key)
    ctx.record_step(table, "resolve key conflicts", "rows that share %s but differ: the most complete row stays "
                    "(ties: first in file order); the other is set aside" % key, rules.TEAM_ASSUMPTION, "drop",
                    len(deduped), len(rows), guarded_by="check keys unique", note="%d rows set aside" % len(set_aside))
    ev.facts[table + ".key_conflicts"] = len(set_aside)
    ok = id_pattern_ok(rows[key], key) & (rows[key] != "")
    ctx.record_step(table, "check id pattern", "%s matches its pattern and is never blank" % key, rules.CHECK_WE_RAN,
                    "check", len(rows), len(rows), cells_changed=int((~ok).sum()), guarded_by="check keys match pattern")
    ev.facts[table + ".id_pattern_bad"] = int((~ok).sum())
    kept_raw = raw.loc[rows.index]
    for col in rows.columns:
        ev.changes.add(table, rows[key], col, kept_raw[col], rows[col],
                       "trim and map label" if col in label_columns else "trim")
    return rows


def fit_call_cost(sent: pd.Series, clicks: pd.Series, cost: pd.Series) -> dict:
    """Least squares messaging_twd = a x sent + b x clicks over the call campaigns."""
    x = np.column_stack([sent.to_numpy(dtype=float), clicks.to_numpy(dtype=float)])
    y = cost.to_numpy(dtype=float)
    if len(y) < 2:
        return {"per_dial": None, "per_conversation": None, "max_residual": None, "campaigns": int(len(y))}
    coef, _, _, _ = np.linalg.lstsq(x, y, rcond=None)
    residual = np.abs(y - x @ coef)
    return {"per_dial": float(coef[0]), "per_conversation": float(coef[1]),
            "max_residual": float(residual.max()), "campaigns": int(len(y)), "residuals": residual}


def clean_campaigns(raw: pd.DataFrame, ctx) -> pd.DataFrame:
    ev = evidence(ctx)
    cfg = ctx.config
    rows = _normalise(raw, ctx, TABLE, "campaign_id", LABEL_COLUMNS)
    n = len(rows)
    out = rows.copy()

    converted, bad_total = {}, 0
    for col in rules.CAMPAIGN_NUMBER_COLUMNS:
        values, converted[col], bad = to_int64(rows[col])
        out[col] = values
        bad_total += int(bad.sum())
    ctx.record_step(TABLE, "convert numbers", "text to whole numbers (Int64); blank stays blank; a value that is "
                    "not a whole number becomes blank and is counted here", rules.CHECK_WE_RAN, "convert", n, n,
                    cells_changed=sum(converted.values()), guarded_by="test_value_changes.py",
                    note="unparseable %d" % bad_total)
    ev.facts["campaigns.unparseable_numbers"] = bad_total

    month_ok = rows["month"].str.fullmatch(MONTH_PATTERN).fillna(False)
    ev.facts["campaigns.month_bad"] = int((~month_ok).sum())

    out["offer_id"] = rows["offer"].map(rules.OFFER_IDS).fillna("")
    unmapped = out["offer_id"] == ""
    ev.facts["campaigns.offer_unmapped"] = int(unmapped.sum())
    if unmapped.any():
        ctx.logger.warning("Warning: %d campaigns name an offer that is not in the approved list: %s",
                           int(unmapped.sum()), sorted(rows.loc[unmapped, "offer"].unique())[:5])
    misuse = (out["objective"] == "winback") & out["offer_id"].isin(rules.RETENTION_OFFERS_CURRENT_CUSTOMERS_ONLY)
    out["offer_allowed"] = (~misuse).astype("boolean")
    out["offer_rule_note"] = pd.Series("", index=rows.index, dtype=object)
    out.loc[misuse, "offer_rule_note"] = ("retention offer for current postpaid customers used on a win-back "
                                         "campaign aimed at former customers")
    ev.facts["campaigns.offer_misuse"] = int(misuse.sum())
    ev.facts["campaigns.offer_misuse_ids"] = sorted(rows.loc[misuse, "campaign_id"])
    ctx.record_step(TABLE, "map offers", "offer name to the approved-offer key; the Renewal discount, Data boost and "
                    "Device credit are for current postpaid customers, so their use on a win-back campaign is "
                    "flagged (offer_allowed False)",
                    rules.fact_sheet("Retention, postpaid only"), "flag", n, n,
                    cells_changed=int(misuse.sum()), guarded_by="check info counts",
                    note="unmapped offers %d" % int(unmapped.sum()))

    seg = rows["target_segment"]
    quality = pd.Series(QUALITY_STATED, index=rows.index, dtype=object)
    quality[seg.isin(rules.SEGMENT_VAGUE)] = QUALITY_VAGUE
    quality[seg.isin(rules.SEGMENT_MISSING)] = QUALITY_MISSING
    out["target_segment_quality"] = quality
    ev.facts["campaigns.segment_quality"] = quality.value_counts().to_dict()
    ev.facts["campaigns.segment_vague_values"] = seg[quality == QUALITY_VAGUE].value_counts().to_dict()
    ctx.record_step(TABLE, "grade audience labels", "target_segment blank, TBD or not yet defined is missing; "
                    "everyone, all subscribers, broad target or general customer base is vague; the rest stated",
                    rules.data_sheet("Audience as the marketer described it"), "flag", n, n,
                    cells_changed=int((quality != QUALITY_STATED).sum()), guarded_by="check info counts",
                    note="; ".join("%s %d" % kv for kv in sorted(ev.facts["campaigns.segment_quality"].items())))

    parts = out[rules.SPEND_PARTS].fillna(0).sum(axis=1)
    identity = (out["spend_twd"].fillna(-1) == parts)
    out["spend_identity_ok"] = identity.astype("boolean")
    ev.facts["campaigns.spend_identity_bad"] = int((~identity).sum())
    ev.facts["campaigns.total_spend"] = int(out["spend_twd"].fillna(0).sum())
    ev.facts["campaigns.paid_spend"] = int(out.loc[out["channel_type"] == "paid", "spend_twd"].fillna(0).sum())
    ctx.record_step(TABLE, "check spend identity", "spend_twd equals media + messaging + offer + creative",
                    rules.data_sheet("Total cost of the campaign, NT$ = `media_twd` + `messaging_twd` + `offer_twd` + "
                                     "`creative_twd`"), "check", n, n, cells_changed=int((~identity).sum()),
                    guarded_by="check spend identity")

    paid = out["channel_type"] == "paid"
    owned = out["channel_type"] == "owned"
    retail = out["channel"] == "Retail Promotion"
    pattern_ok = pd.Series(True, index=rows.index)
    for col in rules.BLANK_ON_PAID:
        pattern_ok &= ~(paid & out[col].notna()) & ~(owned & out[col].isna())
    for col in rules.BLANK_ON_OWNED:
        pattern_ok &= ~(owned & out[col].notna())
        if col != "impressions":
            pattern_ok &= ~(paid & out[col].isna())
    pattern_ok &= ~(retail & out["impressions"].notna()) & ~(paid & ~retail & out["impressions"].isna())
    channel_type_ok = (owned & out["channel"].isin(rules.OWNED_CHANNELS)) | (paid & out["channel"].isin(rules.PAID_CHANNELS))
    out["blank_pattern_ok"] = (pattern_ok & channel_type_ok).astype("boolean")
    ev.facts["campaigns.blank_pattern_bad"] = int((~(pattern_ok & channel_type_ok)).sum())
    ev.facts["campaigns.blank_by_design_cells"] = int(
        out.loc[paid, rules.BLANK_ON_PAID].isna().sum().sum() + out.loc[owned, rules.BLANK_ON_OWNED].isna().sum().sum()
        + out.loc[retail, "impressions"].isna().sum())
    ctx.record_step(TABLE, "check blanks by design", "paid rows blank in sent, messaging_twd and holdout_pct; owned "
                    "rows blank in reach, media_twd and impressions; Retail Promotion blank in impressions; the "
                    "channel matches channel_type; such blanks stay blank, never 0",
                    rules.data_sheet("A column that does not apply to a row is blank"), "check", n, n,
                    cells_changed=ev.facts["campaigns.blank_pattern_bad"], guarded_by="check blank pattern",
                    note="blank-by-design cells %d" % ev.facts["campaigns.blank_by_design_cells"])

    price = out["channel"].map(rules.CHANNEL_PRICES)
    non_call = owned & price.notna()
    expected = (price * out["sent"].astype(float)).round()
    send_ok = pd.Series(pd.NA, index=rows.index, dtype="boolean")
    send_ok[non_call] = (out.loc[non_call, "messaging_twd"].astype(float) == expected[non_call]).to_numpy()
    calls = owned & (out["channel"] == rules.CALL_CHANNEL)
    fit = fit_call_cost(out.loc[calls, "sent"], out.loc[calls, "clicks"], out.loc[calls, "messaging_twd"])
    tolerance = float(cfg["assumptions"]["call_cost_residual_twd"])
    if fit["per_dial"] is not None:
        send_ok[calls] = (fit["residuals"] < tolerance)
    ev.facts["campaigns.call_fit"] = {k: v for k, v in fit.items() if k != "residuals"}
    ev.facts["campaigns.send_cost_bad"] = int((~send_ok.fillna(True)).sum())
    ev.facts["campaigns.owned_non_call"] = int(non_call.sum())
    ev.facts["campaigns.call_campaigns"] = int(calls.sum())
    ratio = (out.loc[calls, "messaging_twd"].astype(float) / out.loc[calls, "sent"].astype(float))
    ev.facts["campaigns.call_cost_per_send_range"] = [float(ratio.min()), float(ratio.max())] if calls.any() else []
    out["send_cost_ok"] = send_ok
    ctx.record_step(TABLE, "check send cost", "owned non-call campaigns: messaging_twd equals round(price x sent) "
                    "with one price per channel (%s); calls: messaging_twd = a x sent + b x clicks fitted by least "
                    "squares, ok when the residual is under NT$%g"
                    % (", ".join("%s %.2f" % kv for kv in rules.CHANNEL_PRICES.items()), tolerance),
                    rules.case_document("they are the same for every campaign on a channel"), "check", n, n,
                    cells_changed=ev.facts["campaigns.send_cost_bad"], guarded_by="test_checks_and_tieouts.py",
                    note="call fit: per dial %s, per conversation %s, largest residual %s" % (
                        None if fit["per_dial"] is None else round(fit["per_dial"], 4),
                        None if fit["per_conversation"] is None else round(fit["per_conversation"], 4),
                        None if fit["max_residual"] is None else round(fit["max_residual"], 4)))

    holdout_start = pd.Timestamp(cfg["facts"]["holdout_start"]["value"]).strftime("%Y-%m")
    out["holdout_expected"] = (owned & (rows["month"] >= holdout_start)).astype("boolean")
    ev.facts["campaigns.holdout_expected"] = int(out["holdout_expected"].sum())
    ev.facts["campaigns.holdout_pct_counts"] = out.loc[owned, "holdout_pct"].value_counts(dropna=False).to_dict()
    ev.facts["campaigns.holdout_pct_bad"] = int(((out["holdout_expected"] & (out["holdout_pct"].fillna(-1) == 0))
                                                 | (owned & ~out["holdout_expected"] & (out["holdout_pct"].fillna(0) != 0))).sum())
    ctx.record_step(TABLE, "flag held-back campaigns", "owned campaigns from %s on are expected to hold one in five "
                    "back; holdout_pct must be above 0 on them and 0 before" % holdout_start,
                    rules.data_sheet("Formosa started holding some customers back in July 2025"), "check", n, n,
                    cells_changed=ev.facts["campaigns.holdout_pct_bad"], guarded_by="check holdout share")

    ev.facts["campaigns.objectives"] = rows["objective"].value_counts().to_dict()
    ev.facts["campaigns.channel_types"] = rows["channel_type"].value_counts().to_dict()
    ev.facts["campaigns.channels"] = sorted(rows["channel"].unique())
    ev.facts["campaigns.offers_by_objective"] = {
        "%s|%s" % (o, f): int(v) for (o, f), v in rows.groupby(["objective", "offer"]).size().items()}
    ev.facts["campaigns.month_min"] = rows["month"].min()
    ev.facts["campaigns.month_max"] = rows["month"].max()
    return out[list(raw.columns) + ADDED_COLUMNS].sort_values("campaign_id", kind="mergesort").reset_index(drop=True)


def sample_message_files(ctx) -> dict:
    """{campaign_id: suffix} from the file names in sample_messages (CMP0001_line.txt -> line)."""
    folder = ctx.paths.data_dir / SAMPLE_MESSAGES_DIR
    files = {}
    if folder.is_dir():
        for p in sorted(folder.iterdir()):
            name = p.name
            if p.is_file() and name.endswith(".txt") and "_" in name:
                files.setdefault(name.split("_", 1)[0], []).append(name)
    return files


def clean_copy(raw: pd.DataFrame, campaigns: pd.DataFrame, ctx) -> pd.DataFrame:
    ev = evidence(ctx)
    cfg = ctx.config
    rows = _normalise(raw, ctx, COPY_TABLE, "campaign_id", [])
    n = len(rows)
    out = rows.copy()
    full = cfg["copy"]["footer_full"]
    short = cfg["copy"]["footer_short"]
    out["has_full_footer"] = rows["body"].str.contains(full, regex=False).astype("boolean")
    out["has_short_footer"] = rows["body"].str.contains(short, regex=False).astype("boolean")
    ev.facts["copy.without_full_footer"] = int((~out["has_full_footer"]).sum())
    ev.facts["copy.with_short_footer"] = int(out["has_short_footer"].sum())
    ctx.record_step(COPY_TABLE, "count footers", "has_full_footer when the body holds the legal footer word for word; "
                    "has_short_footer when it holds the short closing line (a data fact; the compliance audit is a "
                    "later part)", rules.brand_guide("in full, verbatim, as the closing paragraph of the body"), "flag",
                    n, n, cells_changed=ev.facts["copy.without_full_footer"], guarded_by="test_clean_known_answers.py",
                    note="without full footer %d; with short line %d" % (ev.facts["copy.without_full_footer"],
                                                                         ev.facts["copy.with_short_footer"]))

    right = campaigns[["campaign_id", "channel"]].assign(in_campaigns=True)
    merged = ctx.merge(out.reset_index(), right, on="campaign_id", how="outer", validate="one_to_one",
                       name="copy to campaigns")
    missing_copy = merged["index"].isna()
    extra_copy = merged["in_campaigns"].isna()
    ev.facts["copy.campaigns_without_copy"] = int(missing_copy.sum())
    ev.facts["copy.copy_without_campaign"] = int(extra_copy.sum())
    merged = merged[~missing_copy].set_index(merged.loc[~missing_copy, "index"].astype(int))

    files = sample_message_files(ctx)
    expected_suffix = merged["channel"].map(rules.SAMPLE_SUFFIX_BY_CHANNEL).fillna("")
    names, ok = [], []
    for cid, suffix in zip(merged["campaign_id"], expected_suffix):
        candidates = files.get(cid, [])
        wanted = "%s_%s.txt" % (cid, suffix) if suffix else ""
        names.append(candidates[0] if candidates else "")
        ok.append(len(candidates) == 1 and candidates[0] == wanted)
    out["sample_message_file"] = pd.Series(names, index=merged.index)
    out["sample_message_ok"] = pd.Series(ok, index=merged.index).astype("boolean")
    ev.facts["copy.sample_message_mismatch"] = int((~out["sample_message_ok"].fillna(False)).sum())
    ev.facts["copy.sample_message_files"] = sum(len(v) for v in files.values())
    ctx.record_step(COPY_TABLE, "check sample messages", "every campaign has one copy row and one sample message file "
                    "whose suffix matches its channel (email, sms, line, push, call, meta_ad, line_ad, search_ad, store)",
                    rules.data_sheet("The file name ends in the channel"), "check", n, n,
                    cells_changed=ev.facts["copy.sample_message_mismatch"] + ev.facts["copy.campaigns_without_copy"]
                    + ev.facts["copy.copy_without_campaign"], guarded_by="check copy and sample messages",
                    note="campaigns without copy %d; copy without campaign %d; sample file mismatches %d" % (
                        ev.facts["copy.campaigns_without_copy"], ev.facts["copy.copy_without_campaign"],
                        ev.facts["copy.sample_message_mismatch"]))
    columns = list(raw.columns) + ["has_full_footer", "has_short_footer", "sample_message_file", "sample_message_ok"]
    return out[columns].sort_values("campaign_id", kind="mergesort").reset_index(drop=True)
