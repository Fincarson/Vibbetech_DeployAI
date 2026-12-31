"""Part 4: each goal sized in NT$ at Formosa's full scale, as a range, from an assumptions register.

economics.py  the only home of the money formulas (margin, kept-customer value, contact costs, retention value
              and break-evens, upsell value and break-even lift, savings from stopping a campaign, win-back and
              paid profit at an incrementality, payback).
register.py   the assumptions register every sizing formula reads its inputs from.
goal1.py      keep postpaid customers whose notes say they may leave.
goal2.py      earn more from current customers.
goal3.py      win new customers (win-back, paid spend scenarios).
overlap.py    the one-offer-per-customer rule and the counts it removes.
summary.py    the page-one table, value claims, the one-page markdown.
workbook.py   the finance workbook with live formulas.
No module here holds a case number: every input comes from settings.toml, a Part 3 table or a measurement
recorded in the register (a test scans these files for numeric literals).
"""
