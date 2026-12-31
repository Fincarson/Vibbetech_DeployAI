"""The finance workbook (04_sizing_workbook.xlsx): the register, the goal tables and a Calculator of live formulas.

build_sheets(reg_frame, page, goal1_table, goal2_table, goal3_table, reg, pipeline_values) -> ordered dict of sheet
    name to DataFrame. README says what each sheet is; Assumptions is the register (one row per input, the base in
    column D); Goal1, Goal2, Goal3 are the tables; Calculator holds the Goal 1 per-customer values and break-evens
    and the Plan upgrade value per contact as formulas that reference Assumptions cells (simple arithmetic only),
    next to the value the pipeline computed, so a reader can change a save rate or a cost and see the result.
cell_of(reg_frame, id, column="base") -> the Assumptions cell address of an input ("Assumptions!$D$12").
evaluate(formula, resolve) -> float: a small evaluator that allows cell references, numbers, + - * / and
    parentheses only (used by the tests to check every Calculator formula equals the pipeline's value).
"""
import re

import pandas as pd

from formosa.sizing import economics, goal1

SHEET_ASSUMPTIONS, SHEET_CALC = "Assumptions", "Calculator"
BASE_COLUMN = "D"  # id, name, low, base, high: the base value sits in column D of the Assumptions sheet
TOKEN = re.compile(r"\s*(?:(?P<ref>(?:[A-Za-z_][A-Za-z0-9_]*!)?\$?[A-Z]{1,3}\$?\d+)|(?P<num>\d+(?:\.\d+)?)|(?P<op>[-+*/()]))")
CALC_COLUMNS = ["row", "item", "formula", "pipeline_value", "note"]


def cell_of(reg_frame: pd.DataFrame, id: str, column: str = BASE_COLUMN) -> str:
    ids = list(reg_frame["id"])
    if id not in ids:
        raise KeyError("register input %s is not in the Assumptions sheet" % id)
    return "%s!$%s$%d" % (SHEET_ASSUMPTIONS, column, ids.index(id) + 2)


def _calc_rows(reg_frame: pd.DataFrame, values: dict) -> list:
    a = lambda id: cell_of(reg_frame, id)  # noqa: E731
    rows, cells = [], {}

    def add(key, item, formula, value, note):
        row = len(rows) + 2
        cells[key] = "$C$%d" % row
        rows.append({"row": row, "item": item, "formula": formula, "pipeline_value": value, "note": note})

    add("V", "V: value of a kept customer", "=%s*%s*%s" % (a("g1_stock_mean_bill"), a("credit_months"), a("margin")), values["V"], "mean bill of the stock x credit months x margin")
    add("p_eff", "p_eff", "=%s*%s*(1-%s)" % (a("g1_p"), a("g1_tau"), a("g1_nonpayment_share")), values["p_eff"], "p x tau x (1 - non-payment share)")
    add("care", "care only, value per contacted customer", "=%s*%s*%s-%s" % (cells["p_eff"], a("g1_s_care"), cells["V"], a("g1_contact_cost")), values["care"], "p_eff x s_care x V - f")
    add("boost", "care plus Data boost, value per contacted customer", "=%s*%s*(%s-%s)-%s-(1-%s)*%s"
        % (cells["p_eff"], a("g1_s_boost"), cells["V"], a("offer_cost_data_boost"), a("g1_contact_cost"), cells["p_eff"], a("offer_cost_data_boost")), values["boost"],
        "p_eff x s_boost x (V - d) - f - (1 - p_eff) x d")
    add("mix", "plan mix, value per contacted customer", "=%s*%s+(1-%s)*%s" % (a("g1_boost_eligible_share"), cells["boost"], a("g1_boost_eligible_share"), cells["care"]), values["mix"],
        "boost-eligible share x (care plus boost) + the rest x (care only)")
    add("s_care_be", "care-only break-even save rate s_care*", "=%s/(%s*%s)" % (a("g1_contact_cost"), cells["p_eff"], cells["V"]), values["s_care_be"], "f / (p_eff x V)")
    add("s_boost_be", "care plus boost break-even save rate s_boost*", "=(%s+(1-%s)*%s)/(%s*(%s-%s))"
        % (a("g1_contact_cost"), cells["p_eff"], a("offer_cost_data_boost"), cells["p_eff"], cells["V"], a("offer_cost_data_boost")), values["s_boost_be"],
        "[f + (1 - p_eff) x d] / [p_eff x (V - d)]")
    add("annual", "Goal 1 annual value, plan mix", "=%s*%s-%s" % (a("g1_contacts_per_year"), cells["mix"], a("our_fee")), values["annual"],
        "contacts a year x plan-mix value per contacted customer")
    add("pu_contact", "Plan upgrade, value per eligible contact by SMS", "=%s*%s*%s-%s*%s-%s"
        % (a("g2_pu_lift_eligible"), a("margin"), a("g2_pu_earns"), a("g2_pu_treated_rate"), a("offer_cost_plan_upgrade"), a("g2_send_cost_sms")), values["pu_contact"],
        "lift x margin x earns - treated rate x offer cost - send cost")
    add("pu_be", "Plan upgrade, break-even lift by SMS (points)", "=100*(%s+%s*%s)/(%s*%s)"
        % (a("g2_send_cost_sms"), a("g2_pu_treated_rate"), a("offer_cost_plan_upgrade"), a("margin"), a("g2_pu_earns")), values["pu_be"],
        "100 x (send cost + treated rate x offer cost) / (margin x earns)")
    return rows


def calculator_values(reg) -> dict:
    """The pipeline's own values for every Calculator row, from the register through economics.py."""
    v = goal1._inputs(reg, {})
    p_eff = economics.effective_leave_chance(v["p"], v["tau"], v["nonpayment"])
    care = economics.retention_value_per_contact_twd(p_eff, v["s_care"], v["V"], 0, v["f"])
    boost = economics.retention_value_per_contact_twd(p_eff, v["s_boost"], v["V"], v["d_boost"], v["f"])
    mix = v["eligible"] * boost + (1 - v["eligible"]) * care
    return {"V": economics.kept_customer_value_twd(v["bill"], v["months"], float(reg.base("margin"))), "p_eff": p_eff, "care": care, "boost": boost, "mix": mix,
            "s_care_be": economics.break_even_save_rate(p_eff, v["V"], 0, v["f"]), "s_boost_be": economics.break_even_save_rate(p_eff, v["V"], v["d_boost"], v["f"]),
            "annual": v["contacts"] * mix - v["fee"],
            "pu_contact": economics.upsell_value_per_contact_twd(reg.base("g2_pu_lift_eligible"), reg.base("g2_pu_earns"), reg.base("margin"), reg.base("g2_pu_treated_rate"),
                                                                 reg.base("offer_cost_plan_upgrade"), reg.base("g2_send_cost_sms")),
            "pu_be": 100 * economics.break_even_lift(reg.base("g2_send_cost_sms"), reg.base("g2_pu_treated_rate"), reg.base("offer_cost_plan_upgrade"), reg.base("margin"),
                                                     reg.base("g2_pu_earns"))}


def build_sheets(reg_frame: pd.DataFrame, page: pd.DataFrame, goal1_table: pd.DataFrame, goal2_table: pd.DataFrame, goal3_table: pd.DataFrame, reg) -> dict:
    readme = pd.DataFrame({"README": [
        "Formosa Telecom, Part 4: each goal sized in NT$ at full scale. Every value in this workbook comes from the pipeline (python run.py); nothing was typed in.",
        "PageOne: one row per goal with its low, base and high annual value, the assumption that flips it and how the pilot proves it.",
        "Assumptions: the register. One row per input with its low, base and high value, unit, type (case fact, measured, estimate, team assumption, benchmark), "
        "source, where it is used, who at Formosa could confirm it and what would change it. The base value is in column D.",
        "Goal1, Goal2, Goal3: the sizing tables (04_goal1_retention.csv, 04_goal2_upsell.csv, 04_goal3_new_customers.csv).",
        "Calculator: the Goal 1 per-customer values and break-evens and the Plan upgrade value per contact as live formulas that reference the Assumptions cells. "
        "Change a save rate or a cost in Assumptions (column D) and the Calculator shows the result; the pipeline_value column holds the value the pipeline computed.",
        "Values are NT$ unless the unit says otherwise; annual values are run-rates of finance's six-month credit at the 60% margin, net of offer, send and call costs.",
    ]})
    calc = pd.DataFrame(_calc_rows(reg_frame, calculator_values(reg)), columns=CALC_COLUMNS)
    return {"README": readme, "PageOne": page, SHEET_ASSUMPTIONS: reg_frame, "Goal1": goal1_table, "Goal2": goal2_table, "Goal3": goal3_table, SHEET_CALC: calc}


# ---------------------------------------------------------------- the evaluator (cell references, numbers, + - * / and parentheses only)

def tokenize(formula: str) -> list:
    text = formula[1:] if formula.startswith("=") else formula
    tokens, pos = [], 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise ValueError("formula %r has something other than a cell reference, a number, + - * / or parentheses at %d" % (formula, pos))
        tokens.append((m.lastgroup, m.group(m.lastgroup)))
        pos = m.end()
    return tokens


def evaluate(formula: str, resolve) -> float:
    """Evaluate `formula`; `resolve(ref)` returns the number a cell reference holds."""
    tokens = tokenize(formula)
    pos = [0]

    def peek():
        return tokens[pos[0]] if pos[0] < len(tokens) else (None, None)

    def take():
        tok = tokens[pos[0]]
        pos[0] += 1
        return tok

    def factor():
        kind, text = peek()
        if kind == "op" and text == "-":
            take()
            return -factor()
        if kind == "op" and text == "(":
            take()
            value = expr()
            kind, text = take()
            if text != ")":
                raise ValueError("formula %r: missing )" % formula)
            return value
        if kind == "num":
            take()
            return float(text)
        if kind == "ref":
            take()
            return float(resolve(text))
        raise ValueError("formula %r: unexpected %r" % (formula, text))

    def term():
        value = factor()
        while peek()[0] == "op" and peek()[1] in "*/":
            op = take()[1]
            right = factor()
            value = value * right if op == "*" else value / right
        return value

    def expr():
        value = term()
        while peek()[0] == "op" and peek()[1] in "+-":
            op = take()[1]
            right = term()
            value = value + right if op == "+" else value - right
        return value

    value = expr()
    if pos[0] != len(tokens):
        raise ValueError("formula %r: trailing tokens" % formula)
    return value
