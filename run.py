#!/usr/bin/env python3
"""Offline, standard-library analysis. Raw case files and outputs stay local."""
import argparse
import bisect
import calendar
import collections
import csv
import datetime as dt
import hashlib
import json
import math
import random
import re
import statistics
from pathlib import Path

from case_paths import OUTPUT_DIR, add_case_arguments, resolve_case_data, saved_notes_path

CUTOFF = dt.date(2026, 7, 1)
END = dt.date(2026, 6, 30)
POSTPAID = {"postpaid_basic", "postpaid_premium"}
FIELDS = {
    "subscribers": ("sub_id", {"sub_id", "plan_type", "churn_flag", "churn_date", "monthly_arpu_twd", "data_gb", "contract_end", "tenure_months"}),
    "support_tickets": ("ticket_id", {"ticket_id", "sub_id", "date", "category", "free_text_note"}),
    "campaigns": ("campaign_id", {"campaign_id", "month", "channel", "channel_type", "offer", "objective", "spend_twd", "sent", "revenue_twd", "holdout_pct"}),
    "campaign_contacts": ("contact_id", {"contact_id", "campaign_id", "sub_id", "group", "contact_date", "converted", "revenue_twd"}),
    "campaign_copy": ("campaign_id", {"campaign_id", "headline", "body", "cta"}),
}
FULL_FOOTER = "Plan details are governed by the formal contract and the latest published notice. Actual rates, offers, and terms of use are subject to the official website or in-store notice and may change without prior notification. For details, call 0800-XXX-XXX or visit a Formosa Telecom store."
SHORT_FOOTER = "Terms and conditions: formosa-telecom.example/terms"


def date(value):
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y年%m月%d日"):
        try:
            return dt.datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    return None


def numeric(value):
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def total(rows, field):
    return sum(r.get(field) or 0 for r in rows)


def csv_write(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(dict.fromkeys(k for r in rows for k in r))
    if not fields:
        fields = ["status"]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in r.items()})


def json_write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, allow_nan=False, default=str) + "\n", encoding="utf-8")


def clean_keyed_rows(rows, columns, key):
    seen, unique = set(), []
    for row in rows:
        item = {column: (row.get(column) or "").strip() for column in columns}
        signature = tuple(item[column] for column in columns)
        if signature not in seen:
            seen.add(signature)
            unique.append(item)
    counts = collections.Counter(row[key] for row in unique)
    clean = [row for row in unique if row[key] and counts[row[key]] == 1]
    rejected = [{**row, "rejection_reason": "missing_or_conflicting_primary_key"}
                for row in unique if not row[key] or counts[row[key]] > 1]
    return clean, rejected


def load_tables(data, out, new_notes=None):
    tables, inventory, cleaning = {}, [], []
    for name, (key, required) in FIELDS.items():
        source = data / f"{name}.csv"
        with source.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            columns = reader.fieldnames or []
            if not required.issubset(columns):
                raise ValueError(f"{source.name}: required columns missing: {sorted(required - set(columns))}")
            raw = list(reader)
        extra = None
        input_count = len(raw)
        if name == "support_tickets" and new_notes:
            with new_notes.open(encoding="utf-8-sig", newline="") as f:
                additional = csv.DictReader(f)
                if set(additional.fieldnames or []) != set(columns):
                    raise ValueError("The new support-notes export must have the same columns as support_tickets.csv")
                incoming = list(additional)
            incoming_keys = {r[key].strip() for r in incoming}
            raw = [r for r in raw if r[key].strip() not in incoming_keys] + incoming
            input_count += len(incoming)
            cleaning.append({"file":name,"step":"new export supersedes matching note IDs","before":input_count,"after":len(raw),"removed":input_count-len(raw)})
            extra = {"file":str(new_notes),"rows":len(incoming),"sha256":hashlib.sha256(new_notes.read_bytes()).hexdigest()}
        clean, rejected = clean_keyed_rows(raw, columns, key)
        unique_count = len(clean) + len(rejected)
        tables[name] = clean
        inventory.append({"file": source.name, "raw_rows": input_count, "columns": columns, "additional_export":extra,
                          "clean_rows": len(clean), "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                          "missing_after_trim": {c: sum(not r[c] for r in clean) for c in columns}})
        cleaning.extend([{"file": name, "step": "trim strings and remove exact duplicates", "before": len(raw), "after": unique_count, "removed": len(raw)-unique_count},
                         {"file": name, "step": "quarantine missing or conflicting keys", "before": unique_count, "after": len(clean), "removed": len(rejected)}])
        csv_write(out / "quarantine" / f"{name}.csv", rejected)
    return tables, inventory, cleaning


def wilson(k, n):
    if not n:
        return (None, None)
    z = 1.96
    p = k/n
    den = 1+z*z/n
    center = (p+z*z/(2*n))/den
    half = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    return center-half, center+half


def cluster_mean_variance(rows, key):
    values = [r[key] for r in rows]
    mean = statistics.mean(values)
    sums = collections.defaultdict(float)
    for r in rows:
        sums[r["sub_id"]] += r[key]-mean
    m = len(sums)
    variance = sum(v*v for v in sums.values()) * m / (m-1) / len(rows)**2 if m > 1 else None
    return mean, variance


def model_baseline(subs, tickets, out):
    """Structured support-history baseline, not an AI text classifier or uplift model."""
    categories = ["cancel_inquiry", "billing", "coverage", "device", "plan_change", "roaming", "other"]
    by_sub = collections.defaultdict(list)
    for r in tickets:
        if r["date"] and r["date"] <= END:
            by_sub[r["sub_id"]].append(r)
    def features(sid, cutoff):
        earlier = [r for r in by_sub[sid] if r["date"] < cutoff]
        if not earlier:
            return None
        recent = [r for r in earlier if (cutoff-r["date"]).days <= 60]
        return [1.0] + [math.log1p(sum(r["category"] == c for r in recent)) for c in categories] + [min(180, (cutoff-max(r["date"] for r in earlier)).days)/180]
    def cohort(cutoff):
        last = cutoff + dt.timedelta(days=60)
        result = []
        for s in subs:
            if not s["valid_outcome"] or s["churn_date"] and s["churn_date"] < cutoff:
                continue
            x = features(s["sub_id"], cutoff)
            if x:
                result.append((s["sub_id"], x, int(bool(s["churn_date"] and cutoff <= s["churn_date"] < last))))
        return result
    train, test = cohort(dt.date(2026, 1, 1)), cohort(dt.date(2026, 4, 1))
    if not train or not test or len({r[2] for r in train}) < 2:
        return {"status": "insufficient_training_data"}, {}, by_sub
    prevalence = statistics.mean(r[2] for r in train)
    weights = [math.log(prevalence/(1-prevalence))] + [0.0]*8
    for _ in range(240):
        gradients = [0.0]*9
        for _, x, y in train:
            score = max(-30, min(30, sum(w*v for w, v in zip(weights, x))))
            error = 1/(1+math.exp(-score))-y
            for j in range(9):
                gradients[j] += error*x[j]
        weights = [w-.18*(g/len(train)+(.005*w if j else 0)) for j, (w, g) in enumerate(zip(weights, gradients))]
    def score(x):
        return 1/(1+math.exp(-max(-30,min(30,sum(w*v for w,v in zip(weights,x))))))
    predicted = [(sid, score(x), y, float(x[1] > 0)) for sid,x,y in test]
    def auc(values, index):
        ranked = sorted(values, key=lambda r:r[index]); n1=sum(r[2] for r in ranked); n0=len(ranked)-n1
        if not n1 or not n0:
            return None
        rank_sum=0.; i=0
        while i<len(ranked):
            j=i+1
            while j<len(ranked) and ranked[j][index]==ranked[i][index]: j+=1
            rank_sum += ((i+1+j)/2)*sum(r[2] for r in ranked[i:j]); i=j
        return (rank_sum-n1*(n1+1)/2)/(n1*n0)
    top = sorted(predicted,key=lambda r:r[1],reverse=True)[:max(1,math.ceil(.2*len(predicted)))]
    metrics = {"status":"evaluated_baseline", "method":"L2 logistic regression on dated support categories only; 240 fixed gradient steps",
        "training_cutoff":"2026-01-01", "training_outcome_end_exclusive":"2026-03-02", "evaluation_cutoff":"2026-04-01", "evaluation_outcome_end_exclusive":"2026-05-31",
        "train_customers":len(train),"evaluation_customers":len(test),"evaluation_churners":sum(r[2] for r in test),
        "auc":auc(predicted,1),"cancel_category_rule_auc":auc(predicted,3), "precision_top_20_percent":statistics.mean(r[2] for r in top),
        "evaluation_prevalence":statistics.mean(r[2] for r in test),"brier_score":statistics.mean((r[1]-r[2])**2 for r in predicted),
        "features":["intercept"]+categories+["recency_scaled"],"coefficients":weights,
        "limitations":["Only customers with a dated support note before cutoff enter the cohort; results do not generalize to silent customers.",
            "All plan types enter this baseline. No current plan, bill, device, tenure or contract fields are used as historical predictors.",
            "Cohorts may contain the same people at different prediction dates. This is temporal evaluation, not a customer-disjoint experiment.",
            "This is not a validated retention-effect or offer-selection model. No AI text-value improvement is claimed."]}
    csv_write(out/"model_evaluation_predictions.csv",[{"sub_id":sid,"score":p,"churn_next_60_days":y,"cancel_category_rule":rule} for sid,p,y,rule in predicted])
    scores = {s["sub_id"]:score(x) for s in subs if (x:=features(s["sub_id"],CUTOFF)) is not None and s["active_july1"]}
    return metrics,scores,by_sub


def run(args):
    data, out = args.data.resolve(), args.output.resolve()
    for doc in ("FACT_SHEET.md", "DATA_SHEET.md", "brand_guidelines.md"):
        if not (data/doc).exists():
            raise ValueError(f"Missing required case document: {doc}")
    # Documents are required and fingerprinted before the raw files are read.
    documents = {name:hashlib.sha256((data/name).read_bytes()).hexdigest() for name in ("FACT_SHEET.md", "DATA_SHEET.md", "brand_guidelines.md")}
    tables, inventory, cleaning = load_tables(data,out,args.new_notes)
    issues=[]
    for s in tables["subscribers"]:
        s["churn_date_raw"] = s["churn_date"]
        s["churn_date"] = date(s["churn_date"])
        s["contract_end_raw"] = s["contract_end"]
        s["contract_end"] = date(s["contract_end"])
        for key in ("monthly_arpu_twd","data_gb","tenure_months"):
            s[key]=numeric(s[key])
            if s[key] is not None and s[key]<0:
                issues.append({"file":"subscribers","id":s["sub_id"],"field":key,"issue":"negative_value_set_unknown"});s[key]=None
        s["valid_outcome"] = (s["churn_flag"]=="0" and not s["churn_date"] and not s["churn_date_raw"]) or (s["churn_flag"]=="1" and s["churn_date"] is not None and dt.date(2026,1,1)<=s["churn_date"]<=END)
        s["active_july1"]=s["valid_outcome"] and s["churn_flag"]=="0"
        s["unlimited_data"]=s["data_gb"]==999
        if not s["valid_outcome"]:issues.append({"file":"subscribers","id":s["sub_id"],"field":"churn","issue":"inconsistent_or_unknown_outcome_excluded_from_churn_analysis"})
        if s["plan_type"]=="prepaid" and s["contract_end"]:issues.append({"file":"subscribers","id":s["sub_id"],"field":"contract_end","issue":"prepaid_contract_preserved_but_not_used_for_retention"})
    submap={s["sub_id"]:s for s in tables["subscribers"]}
    tickets=tables["support_tickets"]
    for r in tickets:
        r["date_raw"]=r["date"];r["date"]=date(r["date"])
        if not r["date"]:issues.append({"file":"support_tickets","id":r["ticket_id"],"field":"date","issue":"unknown_date_excluded_from_temporal_features"})
        if r["sub_id"] not in submap:issues.append({"file":"support_tickets","id":r["ticket_id"],"field":"sub_id","issue":"unmatched_customer"})
    for c in tables["campaigns"]:
        for k in ("spend_twd","media_twd","messaging_twd","offer_twd","creative_twd","sent","reach","clicks","conversions","revenue_twd","launched_days_after_brief","holdout_pct"):
            c[k]=numeric(c[k])
        if c["spend_twd"] is None or abs(c["spend_twd"]-sum(c[k] or 0 for k in ("media_twd","messaging_twd","offer_twd","creative_twd")))>.01:
            raise ValueError(f"Campaign cost does not reconcile: {c['campaign_id']}")
    cmap={c["campaign_id"]:c for c in tables["campaigns"]}
    contacts=tables["campaign_contacts"]
    for r in contacts:
        r["contact_date"]=date(r["contact_date"]);r["conversion_date"]=date(r["conversion_date"])
        r["converted"]=numeric(r["converted"]);r["revenue_twd"]=numeric(r["revenue_twd"])
        r["mature_30d"]=bool(r["contact_date"] and (END-r["contact_date"]).days>=30)
        r["valid_comparison"]=bool(r["campaign_id"] in cmap and r["contact_date"] and r["converted"] in (0,1) and r["revenue_twd"] is not None and r["revenue_twd"]>=0)
        if r["conversion_date"] and r["contact_date"] and not 0 <= (r["conversion_date"]-r["contact_date"]).days <= 30:
            r["valid_comparison"]=False;issues.append({"file":"campaign_contacts","id":r["contact_id"],"field":"conversion_date","issue":"outside_tracking_window_excluded_from_comparison"})
    contact_pairs=collections.defaultdict(list)
    for r in contacts:contact_pairs[(r["campaign_id"],r["sub_id"])].append(r)
    for pair,rows in contact_pairs.items():
        if len(rows)>1:
            for r in rows:r["valid_comparison"]=False
            issues.append({"file":"campaign_contacts","id":"/".join(pair),"field":"grain","issue":"multiple_customer_campaign_rows_excluded_from_comparison"})
    grouped=collections.defaultdict(list)
    for r in contacts:grouped[r["campaign_id"]].append(r)
    economics=[];ui_campaigns=[]
    for c in tables["campaigns"]:
        rows=[r for r in grouped[c["campaign_id"]] if r["valid_comparison"] and r["mature_30d"]]
        t=[r for r in rows if r["group"]=="treatment"];h=[r for r in rows if r["group"]=="holdout"]
        valid=bool(c["channel_type"]=="owned" and c["holdout_pct"]==20 and t and h and c["sent"])
        row={"campaign_id":c["campaign_id"],"month":c["month"],"objective":c["objective"],"offer":c["offer"],"channel":c["channel"],"channel_type":c["channel_type"],
             "spend_twd":c["spend_twd"],"credited_revenue_twd":c["revenue_twd"],"attributed_margin_less_cost_twd":.6*(c["revenue_twd"] or 0)-(c["spend_twd"] or 0),
             "treatment_sample_n":len(t),"holdout_sample_n":len(h),"evidence":"mature_randomized_comparison" if valid else "attribution_or_incomplete_window",
             "conversion_lift":None,"lift_low":None,"lift_high":None,"estimated_incremental_service_margin_twd":None,"estimated_net_contribution_twd":None,
             "net_contribution_low_twd":None,"net_contribution_high_twd":None,"uncertainty":"not established"}
        if valid:
            pt=total(t,"converted")/len(t);ph=total(h,"converted")/len(h)
            lt,ut=wilson(total(t,"converted"),len(t));lh,uh=wilson(total(h,"converted"),len(h));lift=pt-ph
            mt,vt=cluster_mean_variance(t,"revenue_twd");mh,vh=cluster_mean_variance(h,"revenue_twd")
            net=.6*c["sent"]*(mt-mh)-c["spend_twd"]
            se=.6*c["sent"]*math.sqrt(vt+vh) if vt is not None and vh is not None else None
            row.update({"conversion_lift":lift,"lift_low":lift-math.sqrt((pt-lt)**2+(uh-ph)**2),"lift_high":lift+math.sqrt((ut-pt)**2+(ph-lh)**2),
                        "estimated_incremental_service_margin_twd":.6*c["sent"]*(mt-mh),"estimated_net_contribution_twd":net,
                        "net_contribution_low_twd":net-1.96*se if se is not None else None,"net_contribution_high_twd":net+1.96*se if se is not None else None,
                        "uncertainty":"Sparse outcomes; exploratory intervals" if min(total(t,"converted"),total(h,"converted"))<5 else "Customer-clustered normal interval for revenue; Newcombe-Wilson for conversion difference"})
        economics.append(row)
        ui_campaigns.append({"id":c["campaign_id"],"name":f"{c['offer']} · {c['month']}","goal":"retention" if c["objective"] in ("retention","retain","churn") else "upsell" if c["objective"] in ("upsell","roaming") else "acquisition",
            "channel":c["channel"],"audience":int(c["sent"] or c["reach"] or 0),"spend":c["spend_twd"],"incrementalMargin":row["estimated_net_contribution_twd"],
            "creditedMargin":.6*(c["revenue_twd"] or 0),"lift":row["conversion_lift"],"evidence":"holdout" if valid else "attributed","status":"Review",
            "note":f"{c['objective']}; {len(t)} mature sample treatment rows, {len(h)} holdout rows. {row['uncertainty']}. Full-base estimate uses the campaign's sent count. Finance credit is not realized cash.",
            "sourceObjective":c["objective"],"comparison":row})
    # Background campaign overlap is reported, never conditioned away after assignment.
    treatment_dates=collections.defaultdict(list)
    for r in contacts:
        if r["contact_date"] and r["group"]=="treatment" and cmap.get(r["campaign_id"],{}).get("channel_type")=="owned":treatment_dates[r["sub_id"]].append((r["contact_date"],r["campaign_id"]))
    overlaps=sum(any(r["contact_date"]<=d<=r["contact_date"]+dt.timedelta(days=30) and cid!=r["campaign_id"] for d,cid in treatment_dates[r["sub_id"]]) for r in contacts if r["contact_date"] and r["group"]=="holdout")
    model,scores,by_sub=model_baseline(tables["subscribers"],tickets,out)
    saved_path=args.ai_notes or saved_notes_path(out)
    saved=json.loads(saved_path.read_text(encoding="utf-8")) if saved_path.exists() else {"records":[]}
    annotations={}
    ticketmap={r["ticket_id"]:r for r in tickets}
    for r in saved.get("records",[]):
        original=ticketmap.get(r.get("ticket_id"))
        if not original or r.get("input_sha256")!=hashlib.sha256(original["free_text_note"].encode()).hexdigest():continue
        if r.get("evidence") and r["evidence"] not in original["free_text_note"]:continue
        if r.get("reason")=="unknown" and r.get("cancel_intent")=="unknown":continue
        annotations[r["ticket_id"]]=r
    read_notes=[]
    for r in tickets:
        ai=annotations.get(r["ticket_id"])
        read_notes.append({**r,"interpretation_status":"ai_interpreted_unreviewed" if ai else "unknown",
                           "reason":ai.get("reason") if ai else None,"cancel_intent":ai.get("cancel_intent") if ai else None,
                           "evidence":ai.get("evidence") if ai else None,"human_reviewed":False})
    active=[s for s in tables["subscribers"] if s["active_july1"]]
    active_postpaid=[s for s in active if s["plan_type"] in POSTPAID]
    audiences=[];customer_table=[]
    for s in tables["subscribers"]:
        notes=[r for r in by_sub[s["sub_id"]] if CUTOFF-dt.timedelta(days=60)<=r["date"]<CUTOFF]
        billing=any(r["category"]=="billing" for r in notes)
        current=s["active_july1"] and s["plan_type"] in POSTPAID
        boost=current and s["data_gb"] is not None and s["data_gb"]<999 and not billing
        renewal=current and s["contract_end"] is not None and s["contract_end"]<=dt.date(2026,11,1) and not billing
        # Missing contract end is ambiguous, not proof that a customer is out of contract.
        customer_table.append({**s,"recent_support_contacts":len(notes),"recent_billing_category":billing,"support_history_risk_score":scores.get(s["sub_id"]),"data_boost_rule_eligible":boost,"renewal_discount_rule_eligible":renewal})
        if current:
            action="Care review" if billing else "Cancellation-signal review" if any(r["category"]=="cancel_inquiry" for r in notes) else "Offer eligibility review" if boost or renewal else "No eligible retention offer established"
            audiences.append({"sub_id":s["sub_id"],"action":action,"data_boost_eligible":boost,"renewal_discount_eligible":renewal,
                "device_credit_eligible":s["plan_type"]=="postpaid_premium" and not billing,"suggested_offer":None,"send_ready":False,
                "reason":"Live consent and human clearance required; no offer is automatically assigned.","source":"structured client fields; no automatic text classification"})
    monthly=[]
    for month in range(1,7):
        start=dt.date(2026,month,1);end=dt.date(2026,month,calendar.monthrange(2026,month)[1])
        base=[s for s in tables["subscribers"] if s["valid_outcome"] and s["plan_type"] in POSTPAID and (not s["churn_date"] or s["churn_date"]>=start)]
        left=sum(bool(s["churn_date"] and start<=s["churn_date"]<=end) for s in base)
        monthly.append({"month":start.strftime("%Y-%m"),"postpaid_at_risk_sample":len(base),"left_sample":left,"rate":left/len(base) if base else None,
                        "definition":"FAQ denominator: postpaid customers not left before month began; latest known plan is a proxy, no inferred join-date adjustment"})
    paid=[]
    for channel in sorted({c["channel"] for c in tables["campaigns"] if c["channel_type"]=="paid"}):
        rows=[c for c in tables["campaigns"] if c["channel"]==channel];spend=total(rows,"spend_twd");rev=total(rows,"revenue_twd")
        paid.append({"channel":channel,"spend_twd":spend,"credited_revenue_twd":rev,"conversions":total(rows,"conversions"),"attributed_roas":rev/spend,
                     "attributed_margin_less_cost_twd":.6*rev-spend,"causal_effect":None,"scope":"whole base, 24 months; June outcomes incomplete; not annualized"})
    channels=[]
    for channel in sorted({c["channel"] for c in tables["campaigns"] if c["channel_type"]=="owned"}):
        rows=[c for c in tables["campaigns"] if c["channel"]==channel]
        channels.append({"channel":channel,"historical_cost_per_send_or_dial_twd":total(rows,"messaging_twd")/total(rows,"sent"),
                         "historical_cost_per_connected_conversation_twd":total(rows,"messaging_twd")/total(rows,"clicks") if channel=="Outbound Call" else None,
                         "meaning":"Observed historical ratios, not a guaranteed future quote. Calls are costed with connected conversations per FAQ."})
    copy_audit=[]
    banned=["guaranteed cheapest in taiwan","never drops a connection","guaranteed strongest signal","the only one in the industry","guaranteed to win","guaranteed rebate","fastest network nationwide","guaranteed never to raise prices"]
    for r in tables["campaign_copy"]:
        body=r["body"].replace("\\n","\n").strip();text=" ".join((r["headline"],body,r["cta"]));c=cmap[r["campaign_id"]]
        footer_ok=body.endswith(FULL_FOOTER) or c["channel"] in ("SMS","LINE") and body.endswith(SHORT_FOOTER)
        hits=[phrase for phrase in banned if phrase in text.lower()]
        copy_audit.append({"campaign_id":r["campaign_id"],"channel":c["channel"],"footer_exact":footer_ok,"named_formosa": "formosa telecom" in text.lower(),
                           "banned_exact_phrases":hits,"review_status":"needs_review" if not footer_ok or hits or "formosa telecom" not in text.lower() else "mechanical_checks_passed",
                           "limitation":"Paraphrases, claim substantiation and actual terms still require human review."})
    unknown=sum(r["interpretation_status"]=="unknown" for r in read_notes)
    boost_n=sum(s["data_boost_rule_eligible"] for s in customer_table)
    billing_n=sum(a["action"]=="Care review" for a in audiences)
    summary={"cutoff":"2026-07-01","outcomesThrough":"2026-06-30","source":"Local case pack; synthetic client records, analytically processed",
        "inventory":inventory,"cleaning":cleaning,"activeCustomers":len(active),"activePostpaid":len(active_postpaid),"estimatedActiveBase":len(active)*130,
        "notesTotal":len(tickets),"notesUnknown":unknown,"notesInterpreted":len(annotations),"notesHumanValidated":0,
        "monthlyChurn":monthly,"paidChannels":paid,"channelCosts":channels,"model":model,"copyAuditCount":sum(r["review_status"]=="needs_review" for r in copy_audit),
        "matureComparisons":sum(e["evidence"]=="mature_randomized_comparison" for e in economics),"holdoutRowsWithOtherCampaignContact":overlaps,
        "limitations":["Case records are synthetic; computed results are real analyses of those records, not real-world business outcomes.",
            "Historical holdouts identify within-campaign contact effects, not individual best offers or a retention save rate.",
            "Revenue follows booked six-month finance credit; it is not realized cash. June contacts have incomplete 30-day windows.",
            "Campaign audiences may overlap. Summed campaign estimates are descriptive and do not establish a portfolio-level intervention effect.",
            "Per-campaign intervals are exploratory, especially with sparse conversions. No joint portfolio interval is supplied.",
            "All new notes without saved AI interpretations remain unknown. Existing category flags are structured-data rules, not AI interpretations.",
            "Missing contract end is not assumed out of contract. A 60-day billing-category suppression is a conservative proposed policy, not observed resolution.",
            "Customer scale uses 130; campaign totals already cover the full base. Latest plan values limit historical churn segmentation."]}
    # Build a comparable-scope trend: only mature owned campaigns with a comparison.
    trend=[];cum_net=0.;cum_credit=0.
    for month in sorted({e["month"] for e in economics if e["evidence"]=="mature_randomized_comparison"}):
        same=[e for e in economics if e["month"]==month and e["evidence"]=="mature_randomized_comparison"]
        cum_net+=sum(e["estimated_net_contribution_twd"] for e in same);cum_credit+=sum(.6*e["credited_revenue_twd"]-e["spend_twd"] for e in same)
        trend.append({"date":month+"-01","incremental":cum_net,"attributed":cum_credit})
    snapshot={"schemaVersion":2,"mode":"analysis","provenance":{"label":"Local case analysis","description":"Computed from the supplied synthetic case records. No records uploaded; no retention causal effect established.","generatedAt":"2026-07-01"},
        "campaigns":ui_campaigns,"trend":trend,"segments":[
            {"id":"LOCAL-CARE","name":"Recent billing-category contacts","count":billing_n,"signal":"Structured support category in the previous 60 days; resolution unknown","action":"Care review before promotion under proposed policy","state":"Suppressed"},
            {"id":"LOCAL-BOOST","name":"Data boost rule eligibility","count":boost_n,"signal":"Active postpaid, limited allowance, no recent billing-category flag","action":"Validate consent and review before assigning an offer","state":"Review"},
            {"id":"LOCAL-UNKNOWN","name":"Notes awaiting AI interpretation","count":unknown,"signal":"No saved interpretation matched to the note text","action":"Keep unknown in the review queue","state":"Review"},
            {"id":"LOCAL-AI","name":"AI interpretations awaiting human review","count":len(annotations),"signal":"Saved assistant interpretations; not human-validated labels","action":"Review evidence and correct mistakes before use","state":"Review"}],"analysis":summary}
    for name,rows in tables.items():csv_write(out/"clean"/(name+".csv"),rows)
    for name,rows in (("cleaning_log",cleaning),("quality_issues",issues),("customer_table",customer_table),("read_notes",read_notes),
                      ("review_queue",[r for r in read_notes if r["interpretation_status"]=="unknown" or not r["human_reviewed"]]),("audiences",audiences),
                      ("campaign_economics",economics),("monthly_churn",monthly),("paid_channels",paid),("channel_costs",channels),("copy_audit",copy_audit)):
        csv_write(out/(name+".csv"),rows)
    json_write(out/"inventory.json",inventory);json_write(out/"model_evaluation.json",model);json_write(out/"analysis_summary.json",summary)
    json_write(out/"workspace.json",snapshot)
    sms = next((r["historical_cost_per_send_or_dial_twd"] for r in channels if r["channel"]=="SMS"),0)
    call = next((r["historical_cost_per_connected_conversation_twd"] for r in channels if r["channel"]=="Outbound Call"),0)
    creative = statistics.median(c["creative_twd"] or 0 for c in tables["campaigns"] if c["channel_type"]=="owned")
    fixed = creative + 100000 + 600*call
    treated = min(5000,math.floor((2500000-fixed)/(300+sms)))
    control = math.ceil(treated/4)
    eligible = [s for s in customer_table if s["data_boost_rule_eligible"]]
    bill = statistics.mean(551 if s["plan_type"]=="postpaid_basic" else 950 for s in eligible) if eligible else 0
    pilot = {"status":"illustrative planning scenarios, not client approval or a response forecast","treatment_customers":treated,"holdout_customers":control,
        "eligibility_rule":"Data-boost eligible active postpaid; current fields only; proposed recent-billing suppression; live consent required",
        "estimated_sms_reach_ceiling":int(len(eligible)*130*.74),"connected_care_call_allowance":600,"call_capacity_per_month":2000,
        "creative_allowance_from_historical_median_twd":creative,"technology_allowance_assumption_twd":100000,
        "fixed_and_care_allowance_twd":fixed,"worst_case_total_if_all_treated_redeem_twd":fixed+treated*(300+sms),
        "mean_bill_using_fact_sheet_plan_averages_twd":bill,"scenarios":[],
        "limitations":["The 10% redemption assumption is not observed retention uptake.","All six-month revenue is projected finance credit and stops on cancellation.",
            "Each audience member is contacted once in this scenario. No retention response is estimated from past upsell campaigns.",
            "Sample size and power must be checked against the chosen cohort's baseline risk and break-even effect before launch.",
            "Consent shares are planning ceilings, not per-customer permissions. Technology allowance is an assumption, not a vendor quote."]}
    cost=fixed+treated*(sms+.1*300)
    for lift in (0,.005,.01,.02):
        pilot["scenarios"].append({"assumed_absolute_churn_reduction":lift,"assumed_redemption_rate":.1,"incremental_cost_twd":cost,
            "projected_net_contribution_twd":treated*lift*6*bill*.6-cost,"break_even_absolute_churn_reduction":cost/(treated*6*bill*.6) if treated and bill else None})
    if pilot["worst_case_total_if_all_treated_redeem_twd"]>2500000:raise ValueError("Pilot worst-case cost exceeds the cap")
    json_write(out/"pilot_scenarios.json",pilot)
    templates=[
        {"objective":"retention","offer":"Data boost","channel":"SMS","audience_rule":"Active postpaid; known limited data; no recent billing-category flag; consent and human approval required","message":"Formosa Telecom: Eligible postpaid customers can add 10 GB a month for six months. Review the offer and request activation. "+SHORT_FOOTER},
        {"objective":"upsell","offer":"Plan upgrade","channel":"SMS","audience_rule":"Active basic postpaid; no unresolved complaint; live consent and suitability review required","message":"Formosa Telecom: Move from basic to premium postpaid and receive NT$100 off your monthly bill for the first four months. Ask us about the upgrade. "+SHORT_FOOTER},
        {"objective":"acquire","offer":"Welcome gift","channel":"Google Search","audience_rule":"New lines reached through paid channels; choose and name a past Welcome gift campaign for cost planning","message":"Open a new line with Formosa Telecom and receive a welcome gift. See the offer details before joining. "+FULL_FOOTER}]
    json_write(out/"campaign_drafts.json",{"status":"Assistant-authored proposals; human approval required, no messages sent","drafts":templates})
    json_write(out/"manifest.json",{"pipelineVersion":1,"cutoff":str(CUTOFF),"source_documents":documents,"sources":inventory,"ai_source":str(saved_path) if saved_path.exists() else None,
        "statistical_conventions":{"comparison":"intention to treat within campaign on complete 30-day windows","population_expansion":"sample revenue mean difference times whole-base sent count","net":"60% of incremental finance credit less all recorded campaign costs","revenue_intervals":"customer-clustered normal approximation","conversion_intervals":"Newcombe combination of Wilson intervals"}})
    (out/"DATA_MAP.md").write_text("# Local case data map\n\nCutoff: 1 July 2026. Outcomes recorded through 30 June. No later outcomes are assumed.\n\n"+
        "| File | Raw rows | Clean rows | Grain / key |\n|---|---:|---:|---|\n"+"\n".join(f"| {i['file']} | {i['raw_rows']} | {i['clean_rows']} | {FIELDS[i['file'][:-4]][0]} |" for i in inventory)+
        "\n\n## Joins and time\n\nCustomer IDs join notes and contacts to latest customer fields, not historical snapshots. Campaign IDs join contacts and copy to the whole-base campaign table. A missing customer join in old contacts is preserved because the customer snapshot covers only people served in January to June 2026. Mixed dates are parsed as ISO, day/month/year, or Chinese calendar notation. Missing dates never enter temporal features.\n\n## Decisions and exclusions\n\nTrim strings and remove normalized exact duplicates. Conflicting primary keys are quarantined rather than arbitrarily resolved. Non-identical repeated customer/campaign rows are excluded from randomized comparisons. Unknown or inconsistent outcomes are excluded from churn analysis, not relabeled. June contact windows are incomplete. Missing contract dates are not proof of eligibility. The historical model uses only pre-cutoff support categories and recency.\n\n## Evidence limits\n\n"+"\n".join("- "+s for s in summary["limitations"])+"\n")
    print(json.dumps({"output":str(out),"clean_customers":len(submap),"clean_notes":len(tickets),"clean_contacts":len(contacts),"mature_campaign_comparisons":summary["matureComparisons"],
                      "ai_interpreted_unreviewed":len(annotations),"unknown_notes":unknown,"baseline_auc":model.get("auc")},indent=2))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    add_case_arguments(parser)
    parser.add_argument("--output",type=Path,default=OUTPUT_DIR/"formosa")
    parser.add_argument("--ai-notes",type=Path,help="Saved AI output JSON; unmatched notes remain unknown")
    parser.add_argument("--new-notes",type=Path,help="Append a same-column notes export; new records supersede matching note IDs, changed text loses old AI interpretations")
    arguments=parser.parse_args()
    try:
        arguments.data = resolve_case_data(arguments.data, arguments.foundation)
        run(arguments)
    except (ValueError,FileNotFoundError) as error:raise SystemExit(f"Analysis stopped: {error}")
