"""Part 2 cleaning: one small module per job. The clean stage (stages/clean.py) calls them in order.

rules        allowed values, ID patterns, blank-by-design patterns, channel prices, leaky columns, source labels
text         trimming, exact dedupe, key conflicts, ID pattern checks
dates        explicit date parsing (three patterns) and the day-first evidence
labels       mapping raw spellings to clean values; unexpected values flagged, never invented
changes      ValueChanges (one row per changed cell) and the date-format table
issues       IssueRegister (one row per problem)
evidence     the holder the stage hangs on ctx for the collectors above
subscribers  clean_subscribers -> customers table
notes        clean_notes -> notes table and review rows (case pack and new notes)
campaigns    clean_campaigns, clean_copy
contacts     clean_contacts
crosschecks  cross-field and cross-file checks, each returning the offending rows
asof         what was known when
tieouts      the tie-out table
dictionary   the data dictionary of every clean table
"""
