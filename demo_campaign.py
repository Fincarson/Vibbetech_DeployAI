"""Invented inputs for exercising the same brief compiler used by the offline app."""
import base64
import datetime as dt
import json
import sqlite3

import pandas as pd

from export_proposals import proposal
from formosa import config
from formosa.ai.codebook import Codebook
from formosa.core.errors import InputError
from formosa.engine import brief, offers, service
from formosa.paths import Paths

CHANNELS = {
    "retention": "Outbound Call",
    "upsell": "SMS",
    "winback": "SMS",
    "acquire": "Google Search",
}
DEMO_NOTICE = "DEMO ONLY. Customer records and forecasts are invented. Do not use this pack to send a campaign."


def demo_tables(note_labels=()):
    customers = pd.DataFrame([
        {"sub_id": f"DEMO_{i:03d}", "plan_type": "postpaid_basic", "monthly_arpu_twd": 420 + i % 5 * 30,
         "active_on_2026_07_01": i < 240, "is_postpaid": True, "is_family_or_business": False,
         "is_prepaid": False, "unlimited_data": i % 7 == 0,
         "churn_flag": int(i >= 240), "churn_date": "2026-06-14" if i >= 240 else ""}
        for i in range(340)
    ])
    notes = pd.DataFrame([
        {"sub_id": f"DEMO_{i:03d}", "status": "labelled", "date_known": True, "date": "2026-06-20",
         "leave_signal": "considering" if i < 96 else "none", "reasons": "bill_problem" if i < 9 else "more_data"}
        for i in range(105)
    ])
    for label in note_labels:
        notes.loc[len(notes)] = {
            "sub_id": f"DEMO_{105 + label['customer']:03d}", "status": "labelled",
            "date_known": True, "date": label["date"], "leave_signal": label["leave_signal"],
            "reasons": ";".join(label["reasons"]),
        }
    campaigns = pd.DataFrame([
        ("DEMO_CALL", "data_boost", "Outbound Call", "2026-04", 19, 3400, 0, 350),
        ("DEMO_UPGRADE", "plan_upgrade", "SMS", "2026-04", 21, 5900, 0, 150),
        ("DEMO_WINBACK", "comeback_offer", "SMS", "2026-04", 17, 4250, 0, 170),
        ("DEMO_SEARCH", "welcome_gift", "Google Search", "2026-04", 36, 6120, 10500, 600),
    ], columns=["campaign_id", "offer_id", "channel", "month", "conversions", "offer_twd", "media_twd", "creative_twd"])
    lifts = pd.DataFrame([
        ("eligible", "Plan upgrade among eligible customers", 21, 400, 2.2, -0.4, 4.5, 5.25, 3.05),
        ("offer", "comeback_offer", 17, 240, 2.0, -1.0, 5.1, 7.08, 5.08),
    ], columns=["pool_kind", "pool", "conv_treated", "rows_treated", "lift_points", "range_low", "range_high", "rate_treated_pct", "rate_held_pct"])
    register = pd.DataFrame([
        ("margin", .55, .55, .55),
        ("g2_send_cost_outbound_call_if_answered_converses", 8.5, 8.5, 8.5),
        ("g2_send_cost_sms", .8, .8, .8),
        ("g2_pu_earns", 1620, 1620, 1620),
        ("g2_pu_treated_rate", .0525, .0525, .0525),
        ("g2_pu_lift_eligible", -.004, .022, .045),
        ("g3_winback_revenue_per_return", 2120, 2120, 2120),
        ("g3_paid_incrementality_owned", .25, .25, .25),
    ], columns=["id", "low", "base", "high"])
    break_evens = pd.DataFrame([
        ("Goal 1", "care-only break-even", .01),
        ("Goal 1", "care plus Data boost break-even", .1),
        ("Goal 1", "boost beats care", .12),
        ("Goal 2", "plan upgrade break-even lift by SMS", .8),
        ("Goal 3", "win-back break-even caused share", .38),
        ("Goal 3", "Google Search break-even incrementality", .53),
    ], columns=["goal", "item", "break_even"]).assign(scenario="base", unit="demo")
    return {
        "clean.customers": customers,
        "clean.contacts": pd.DataFrame(columns=["sub_id", "contact_date", "group", "channel_type"]),
        "clean.campaigns": campaigns,
        "notes.read": notes,
        "analysis.campaign_lift": lifts,
        "analysis.campaign_money": pd.DataFrame(columns=["group_kind", "group"]),
        "analysis.acquisition_channels": pd.DataFrame([("Google Search", 36, 63360)],
                                                       columns=["channel", "new_lines", "credited_revenue_twd"]),
        "sizing.register": register,
        "sizing.break_evens": break_evens,
        "sizing.goal1": pd.DataFrame([
            ("care only", "low", -7), ("care only", "base", 38), ("care only", "high", 87),
            ("care plus Data boost", "low", -25), ("care plus Data boost", "base", 48), ("care plus Data boost", "high", 140),
        ], columns=["arm", "scenario", "value_per_contact_twd"]),
        "sizing.goal3": pd.DataFrame([
            ("win-back", "all win-back with the Comeback offer", "base", .45, 3.1),
            ("win-back", "win-back by channel: sms", "base", .45, 3.1),
            ("paid acquisition", "channel: Google Search", "base", .58, 4.8),
        ], columns=["block", "item", "scenario", "caused_share", "payback_months"]),
    }


def accepted_demo_labels(note_labels, cutoff, codebook):
    if not isinstance(note_labels, list) or len(note_labels) > 25:
        raise InputError("Upload up to 25 fictional notes.")
    accepted = []
    for label in note_labels:
        if (not isinstance(label, dict) or set(label) != {"customer", "date", "leave_signal", "reasons"}
                or type(label["customer"]) is not int or not 0 <= label["customer"] < 25
                or not isinstance(label["date"], str)
                or not isinstance(label["leave_signal"], str) or label["leave_signal"] not in codebook.leave_signals
                or not isinstance(label["reasons"], list) or len(label["reasons"]) > codebook.max_reasons
                or any(not isinstance(reason, str) or reason not in codebook.reasons for reason in label["reasons"])):
            raise InputError("Label the fictional CSV again before applying it.")
        try:
            date = dt.date.fromisoformat(label["date"])
        except ValueError:
            raise InputError("Use YYYY-MM-DD dates in the support-notes CSV.") from None
        if label["date"] != date.isoformat():
            raise InputError("Use YYYY-MM-DD dates in the support-notes CSV.")
        if date < cutoff:
            accepted.append(label)
    return accepted


def generate_demo(values, folder, cfg=None, call=None, note_label=None, note_labels=None):
    cfg = cfg if cfg is not None else config.load_settings()
    if note_label is not None:
        if note_labels or not isinstance(note_label, dict) or set(note_label) != {"leave_signal", "reasons"}:
            raise InputError("Label the fictional CSV again before applying it.")
        note_labels = [dict(note_label, customer=0, date="2026-06-25")]
    codebook = Codebook(cfg["ai"]["note_prompt_version"])
    labels = accepted_demo_labels([] if note_labels is None else note_labels, dt.date.fromisoformat(values["brief_date"]), codebook)
    risk_labels = [label for label in labels if label["leave_signal"] in ("decided", "considering")]
    if values["objective"] == "retention" and risk_labels:
        cfg["demo_support_signal"] = {
            "leave_signal": "decided" if any(label["leave_signal"] == "decided" for label in risk_labels) else "considering",
            "reasons": sorted({reason for label in risk_labels for reason in label["reasons"]}),
        }
    cfg["demo_notice"] = DEMO_NOTICE
    cfg["facts"]["sample_ratio"]["value"] = 1
    cfg["pilot"]["message_stratum"] = False
    paths = Paths.resolve(data_dir=folder / "unused", ai_dir=folder / "unused")
    packs = folder / "packs"
    ctx = service.context_from_tables(paths, cfg, demo_tables(labels), folder)
    file = brief.write_form(folder / "brief.xlsx", cfg, offers.catalogue(cfg), values=values)
    outcome = service.brief_to_pack(file, out_dir=packs, paths=paths, ctx=ctx, live=call is not None, call=call)
    result = {"verdict": outcome.verdict, "message": "Demo campaign pack created." if outcome.status == "pack" else outcome.message,
              "questions": outcome.questions, "files": [], "appliedNoteLabels": len(labels)}
    for name in outcome.files:
        body = (packs / outcome.folder / name).read_bytes()
        if name.endswith(".md") and outcome.status != "pack":
            body = (DEMO_NOTICE + "\n\n").encode() + body
        result["files"].append({"id": name, "name": "DEMO-" + name, "content": base64.b64encode(body).decode("ascii")})
    if call is not None and outcome.status == "pack":
        result["copySource"] = "template" if outcome.needs_live_run else "ai"
        if outcome.needs_live_run:
            result["message"] = "The AI response did not pass validation. This pack uses template wording."
        for path in sorted((paths.ai_outputs_dir() / "campaign_drafts/outputs").glob("*.json")):
            result["files"].append({"id": path.name, "name": "DEMO-" + path.name,
                                    "content": base64.b64encode(path.read_bytes()).decode("ascii")})
    if outcome.verdict == "pass":
        result["preview"] = outcome.copy_preview
        with sqlite3.connect((packs / ".portfolio.sqlite3").as_uri() + "?mode=ro", uri=True) as db:
            saved = db.execute("SELECT payload FROM reservations WHERE id = ?", (outcome.brief_id,)).fetchone()[0]
        plan = proposal(json.loads(saved)["summary"])
        plan["id"] = "DEMO_" + plan["id"]
        plan["offer"] = "Demo " + plan["offer"]
        result["proposals"] = {"schemaVersion": 1, "kind": "campaign-proposals",
                               "generatedAt": dt.datetime.now(dt.timezone.utc).isoformat(), "campaigns": [plan]}
    return result
