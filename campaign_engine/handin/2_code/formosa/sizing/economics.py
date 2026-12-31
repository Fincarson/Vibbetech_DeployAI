"""The only home of the money formulas. Plain functions on plain numbers; units in the names.

Shares are fractions (0.05 means 5%), never percentages; the callers convert points with 100.
margin_on(revenue_twd, margin) -> NT$ margin on revenue.
kept_customer_value_twd(bill_twd, credit_months, margin, survival_months=None) -> V, the margin on finance's
    credit for one kept customer: bill x credit months x margin, scaled down when the customer stays only
    `survival_months` of the credit (a saved customer who leaves inside the credit stops earning).
effective_leave_chance(p, timing_share, nonpayment_share) -> p_eff = p x tau x (1 - nonpayment share).
retention_value_per_contact_twd(p_eff, save_rate, value_kept_twd, offer_cost_twd, contact_cost_twd)
    -> p_eff x s x (V - d) - f - (1 - p_eff) x d; with d = 0 this is the care-call-only value p_eff x s x V - f.
break_even_save_rate(p_eff, value_kept_twd, offer_cost_twd, contact_cost_twd)
    -> [f + (1 - p_eff) x d] / [p_eff x (V - d)]; with d = 0 it is f / (p_eff x V).
boost_beats_care_save_rate(p_eff, care_save_rate, value_kept_twd, offer_cost_twd)
    -> the boost save rate above which care plus boost beats care alone at `care_save_rate`.
contact_costs_twd(prices, per_dial_twd, per_conversation_twd, conversation_share_past, answered_share)
    -> {channel: NT$ per contact} with two Outbound Call entries: CALL_PAST (per dial + per conversation x the
    past conversation share) and CALL_ANSWERED (per dial + per conversation x the answered share).
upsell_value_per_contact_twd(lift, earns_twd, margin, treated_rate, offer_cost_twd, send_cost_twd)
    -> lift x margin x earns - treated rate x offer cost - send cost (the offer is paid to every taker).
break_even_lift(send_cost_twd, treated_rate, offer_cost_twd, margin, earns_twd)
    -> (send cost + treated rate x offer cost) / (margin x earns), a fraction.
later_passes_needed(offer_cost_twd, earns_per_pass_twd, margin) -> passes a taker must buy to repay a free pass.
caused_revenue_twd(lift, sent, revenue_per_conversion_twd) -> lift x sent x revenue per conversion.
saving_from_stopping_twd(spend_twd, caused_revenue_twd, margin) -> spend - margin x caused revenue.
campaign_profit_twd(revenue_twd, spend_twd, margin, incrementality=1) -> margin x i x revenue - spend.
break_even_incrementality(spend_twd, revenue_twd, margin) -> spend / (margin x revenue); also the break-even
    caused share of credited revenue.
payback_months(cost_twd, revenue_per_unit_twd, credit_months, margin) -> cost / (margin x revenue per month).
break_even_drop_points(p_eff, value_kept_twd, offer_cost_twd, contact_cost_twd) -> the drop in churn (points) at which a
    contacted arm pays against its held-back group: 100 x p_eff x break-even save rate = 100 x [f + (1 - p_eff) x d] / (V - d)
    (with d = 0: 100 x f / V, which does not depend on p_eff).
boost_over_care_drop_points(churn_care, value_kept_twd, offer_cost_twd) -> the extra drop (points) the boost arm needs
    below the care arm to pay for the offer: 100 x d x (1 - churn_care) / (V - d), where churn_care is the care arm's
    churn (a planning value p_eff x (1 - s_care), or the observed one in the readout).
"""

CALL_PAST = "Outbound Call past"
CALL_ANSWERED = "Outbound Call if answered converses"


def margin_on(revenue_twd: float, margin: float) -> float:
    return float(margin) * float(revenue_twd)


def kept_customer_value_twd(bill_twd: float, credit_months: float, margin: float, survival_months=None) -> float:
    value = float(bill_twd) * float(credit_months) * float(margin)
    if survival_months is None:
        return value
    return value * float(survival_months) / float(credit_months)


def effective_leave_chance(p: float, timing_share: float, nonpayment_share: float) -> float:
    return float(p) * float(timing_share) * (1 - float(nonpayment_share))


def retention_value_per_contact_twd(p_eff: float, save_rate: float, value_kept_twd: float, offer_cost_twd: float,
                                    contact_cost_twd: float) -> float:
    p_eff, d = float(p_eff), float(offer_cost_twd)
    return p_eff * float(save_rate) * (float(value_kept_twd) - d) - float(contact_cost_twd) - (1 - p_eff) * d


def break_even_save_rate(p_eff: float, value_kept_twd: float, offer_cost_twd: float, contact_cost_twd: float) -> float:
    p_eff, d = float(p_eff), float(offer_cost_twd)
    denominator = p_eff * (float(value_kept_twd) - d)
    if denominator <= 0:
        return float("inf")
    return (float(contact_cost_twd) + (1 - p_eff) * d) / denominator


def boost_beats_care_save_rate(p_eff: float, care_save_rate: float, value_kept_twd: float, offer_cost_twd: float) -> float:
    p_eff, d, v = float(p_eff), float(offer_cost_twd), float(value_kept_twd)
    denominator = p_eff * (v - d)
    if denominator <= 0:
        return float("inf")
    return (p_eff * float(care_save_rate) * v + (1 - p_eff) * d) / denominator


def contact_costs_twd(prices: dict, per_dial_twd: float, per_conversation_twd: float, conversation_share_past: float,
                      answered_share: float) -> dict:
    costs = {str(k): float(v) for k, v in prices.items()}
    costs[CALL_PAST] = float(per_dial_twd) + float(per_conversation_twd) * float(conversation_share_past)
    costs[CALL_ANSWERED] = float(per_dial_twd) + float(per_conversation_twd) * float(answered_share)
    return costs


def upsell_value_per_contact_twd(lift: float, earns_twd: float, margin: float, treated_rate: float, offer_cost_twd: float,
                                 send_cost_twd: float) -> float:
    return float(lift) * float(margin) * float(earns_twd) - float(treated_rate) * float(offer_cost_twd) - float(send_cost_twd)


def break_even_lift(send_cost_twd: float, treated_rate: float, offer_cost_twd: float, margin: float, earns_twd: float) -> float:
    denominator = float(margin) * float(earns_twd)
    if denominator <= 0:
        return float("inf")
    return (float(send_cost_twd) + float(treated_rate) * float(offer_cost_twd)) / denominator


def later_passes_needed(offer_cost_twd: float, earns_per_pass_twd: float, margin: float) -> float:
    denominator = float(margin) * float(earns_per_pass_twd)
    if denominator <= 0:
        return float("inf")
    return float(offer_cost_twd) / denominator


def caused_revenue_twd(lift: float, sent: float, revenue_per_conversion_twd: float) -> float:
    return float(lift) * float(sent) * float(revenue_per_conversion_twd)


def saving_from_stopping_twd(spend_twd: float, caused_revenue_twd: float, margin: float) -> float:
    return float(spend_twd) - float(margin) * float(caused_revenue_twd)


def campaign_profit_twd(revenue_twd: float, spend_twd: float, margin: float, incrementality: float = 1) -> float:
    return float(margin) * float(incrementality) * float(revenue_twd) - float(spend_twd)


def break_even_incrementality(spend_twd: float, revenue_twd: float, margin: float) -> float:
    denominator = float(margin) * float(revenue_twd)
    if denominator <= 0:
        return float("inf")
    return float(spend_twd) / denominator


def payback_months(cost_twd: float, revenue_per_unit_twd: float, credit_months: float, margin: float) -> float:
    monthly_margin = float(margin) * float(revenue_per_unit_twd) / float(credit_months)
    if monthly_margin <= 0:
        return float("inf")
    return float(cost_twd) / monthly_margin


def break_even_drop_points(p_eff: float, value_kept_twd: float, offer_cost_twd: float, contact_cost_twd: float) -> float:
    s = break_even_save_rate(p_eff, value_kept_twd, offer_cost_twd, contact_cost_twd)
    return float("inf") if s == float("inf") else 100.0 * float(p_eff) * s


def boost_over_care_drop_points(churn_care: float, value_kept_twd: float, offer_cost_twd: float) -> float:
    d, v = float(offer_cost_twd), float(value_kept_twd)
    if v - d <= 0:
        return float("inf")
    return 100.0 * d * (1.0 - float(churn_care)) / (v - d)
