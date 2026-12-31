"""The ledger: reservations against the NT$2.5M pilot budget (a card hold) and calls per month against 2,000.

Ledger(cfg): reserve(campaign_id, lines, calls_per_month, months, funding, cap_twd) -> (ok, message). A pilot
    reservation that would take the pilot total above its budget is refused with the fact sheet's words ("Above
    that, the CFO decides"); pilot calls above the monthly cap are refused the same way (the campaign builder
    resizes before reserving). A campaign funded by Formosa's regular budget (funding "regular") is recorded
    with its own cap, checked against that cap only, and never counted against the pilot's NT$2.5M. Calls always share the call-centre cap.
    release(campaign_id) removes a reservation (a recheck replaces its record).
reserved_total() counts pilot money; regular_total() counts regular money; calls_per_month() counts all calls.
table() -> DataFrame for 05_ledger.csv: one row per reservation line (campaign_id, funding, line, reserved_twd)
    plus the totals, the reserve left and the calls per month against the cap.
Lines are: sends, offers (at the reservation rate), media, creative, fee; every figure is reserved, not spent.
"""
import math

import pandas as pd

from formosa.core.errors import InputError

COLUMNS = ["campaign_id", "funding", "line", "reserved_twd", "calls_per_month", "months", "cap_twd", "reserve_left_twd", "calls_cap_per_month", "calls_left_per_month", "note"]
CFO = "Above that, the CFO decides."
PILOT, REGULAR = "pilot", "regular"
LINES = ("sends", "offers", "media", "creative", "fee")


class Ledger:
    def __init__(self, cfg: dict):
        self.budget = float(cfg["facts"]["pilot_budget_twd"]["value"])
        self.call_cap = float(cfg["facts"]["call_cap_per_month"]["value"])
        self.entries = {}  # campaign_id -> {"lines": {line: twd}, "calls_per_month": x, "months": n, "funding": pilot|regular, "cap": twd}

    def _pilot(self) -> dict:
        return {k: e for k, e in self.entries.items() if e["funding"] == PILOT}

    def reserved_total(self) -> float:
        return float(sum(sum(e["lines"].values()) for e in self._pilot().values()))

    def regular_total(self) -> float:
        return float(sum(sum(e["lines"].values()) for e in self.entries.values() if e["funding"] != PILOT))

    def calls_per_month(self) -> float:
        return float(sum(e["calls_per_month"] for e in self.entries.values()))

    def left(self) -> float:
        return self.budget - self.reserved_total()

    def reserve(self, campaign_id: str, lines: dict, calls_per_month: float = 0.0, months: int = 3, funding: str = PILOT, cap_twd=None) -> tuple:
        values = [*lines.values(), calls_per_month] + ([] if cap_twd is None else [cap_twd])
        if not lines or set(lines) - set(LINES) or any(not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in values):
            raise InputError("Reservation amounts and calls must be finite nonnegative numbers.")
        if funding not in (PILOT, REGULAR) or not isinstance(months, int) or months <= 0:
            raise InputError("Choose pilot or regular funding and a positive number of months.")
        total = float(sum(lines.values()))
        funding = funding or PILOT
        if self.calls_per_month() + calls_per_month > self.call_cap + 1e-6:
            return False, "Shared call capacity exceeded. " + CFO
        if funding != PILOT:
            cap = float(cap_twd) if cap_twd is not None else total
            if total > cap + 1e-6:
                return False, "Reserving NT$%s for %s is above its own cap of NT$%s (regular budget)." % (_n(total), campaign_id, _n(cap))
            self.entries[campaign_id] = {"lines": {k: float(v) for k, v in lines.items()}, "calls_per_month": float(calls_per_month), "months": int(months),
                                         "funding": funding, "cap": cap}
            return True, "reserved NT$%s for %s from the regular budget (its cap NT$%s; not counted against the NT$%s pilot)" % (_n(total), campaign_id, _n(cap), _n(self.budget))
        if self.reserved_total() + total > self.budget + 1e-6:
            return False, ("Reserving NT$%s for %s would take the pilot to NT$%s, above its NT$%s all in. %s"
                           % (_n(total), campaign_id, _n(self.reserved_total() + total), _n(self.budget), CFO))
        self.entries[campaign_id] = {"lines": {k: float(v) for k, v in lines.items()}, "calls_per_month": float(calls_per_month), "months": int(months),
                                     "funding": PILOT, "cap": self.budget}
        return True, "reserved NT$%s for %s (NT$%s of NT$%s left)" % (_n(total), campaign_id, _n(self.left()), _n(self.budget))

    def release(self, campaign_id: str) -> None:
        self.entries.pop(campaign_id, None)

    def table(self) -> pd.DataFrame:
        rows = []
        running = 0.0
        calls = 0.0
        for cid in sorted(self.entries):
            e = self.entries[cid]
            pilot = e["funding"] == PILOT
            own = 0.0
            for line in LINES:
                if line in e["lines"]:
                    if pilot:
                        running += e["lines"][line]
                    own += e["lines"][line]
                    rows.append({"campaign_id": cid, "funding": e["funding"], "line": line, "reserved_twd": round(e["lines"][line], 2), "calls_per_month": "", "months": e["months"],
                                 "cap_twd": self.budget if pilot else e["cap"], "reserve_left_twd": round((self.budget - running) if pilot else (e["cap"] - own), 2),
                                 "calls_cap_per_month": self.call_cap if pilot else "", "calls_left_per_month": "",
                                 "note": "reserved, not spent: a card hold released under the stop rule" if pilot else
                                 "regular budget (Formosa's usual campaign and media spend): reserved, not spent; never counted against the pilot"})
            if pilot:
                calls += e["calls_per_month"]
            rows.append({"campaign_id": cid, "funding": e["funding"], "line": "total", "reserved_twd": round(sum(e["lines"].values()), 2), "calls_per_month": round(e["calls_per_month"], 1),
                         "months": e["months"], "cap_twd": self.budget if pilot else e["cap"], "reserve_left_twd": round((self.budget - running) if pilot else (e["cap"] - own), 2),
                         "calls_cap_per_month": self.call_cap if pilot else "", "calls_left_per_month": round(self.call_cap - calls, 1) if pilot else "",
                         "note": "every outbound call of the pilot goes to the Goal 1 care list; care call-backs share the cap" if pilot else
                         "runs beside the pilot from the regular budget, with its own held-back group and the same checks"})
        rows.append({"campaign_id": "zz_all", "funding": PILOT, "line": "total reserved", "reserved_twd": round(self.reserved_total(), 2), "calls_per_month": round(self.calls_per_month(), 1),
                     "months": "", "cap_twd": self.budget, "reserve_left_twd": round(self.left(), 2), "calls_cap_per_month": self.call_cap,
                     "calls_left_per_month": round(self.call_cap - self.calls_per_month(), 1),
                     "note": "pilot campaigns only; the reserve left moves between approved campaigns under the written stop rule, inside the NT$%s" % _n(self.budget)})
        if self.regular_total():
            rows.append({"campaign_id": "zz_regular", "funding": REGULAR, "line": "total regular", "reserved_twd": round(self.regular_total(), 2), "calls_per_month": "", "months": "",
                         "cap_twd": "", "reserve_left_twd": "", "calls_cap_per_month": "", "calls_left_per_month": "",
                         "note": "campaigns funded by the regular budget; shown for the record, outside the pilot's NT$%s" % _n(self.budget)})
        return pd.DataFrame(rows, columns=COLUMNS)


def _n(value) -> str:
    return "{:,}".format(int(round(float(value))))
