"""The evidence collectors the clean stage hangs on the run context (ctx.evidence).

Evidence.changes      ValueChanges (02_value_changes.csv)
Evidence.date_formats DateFormats (02_date_formats.csv)
Evidence.issues       IssueRegister (02_issues.csv)
Evidence.facts        plain counts the cleaning functions found, read back by the stage for the issue
                      register, the checks, the tie-outs and the headline numbers ({name: value})
evidence(ctx) returns the holder, creating it on first use, so a test can call one cleaning function with a
bare RunContext.
"""
from dataclasses import dataclass, field

from formosa.cleaning.changes import DateFormats, ValueChanges
from formosa.cleaning.issues import IssueRegister


@dataclass
class Evidence:
    changes: ValueChanges = field(default_factory=ValueChanges)
    date_formats: DateFormats = field(default_factory=DateFormats)
    issues: IssueRegister = field(default_factory=IssueRegister)
    facts: dict = field(default_factory=dict)


def evidence(ctx) -> Evidence:
    holder = getattr(ctx, "evidence", None)
    if holder is None:
        holder = Evidence()
        ctx.evidence = holder
    return holder
