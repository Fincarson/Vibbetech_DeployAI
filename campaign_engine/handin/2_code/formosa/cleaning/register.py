"""build_issues(facts, cfg) -> the IssueRegister for 02_issues.csv: one row per problem, every count from code.

Issue ids are stable: SUB (customers), TCK (notes), CMP (campaigns), CPY (copy), CT (contacts), MISSING (not in
the data). The register also lists what the data cannot tell us (kind missing).
"""
from formosa.cleaning import rules
from formosa.cleaning.issues import IssueRegister

DS, FS, TA, CW = rules.data_sheet, rules.fact_sheet, rules.TEAM_ASSUMPTION, rules.CHECK_WE_RAN


def build_issues(f: dict, cfg: dict) -> IssueRegister:
    reg = IssueRegister()
    add = reg.add
    padded = f["subscribers.padded_cells"]
    fmt_raw = f["subscribers.date_formats_raw"]["contract_end"]
    blanks = f["subscribers.profile_blanks"]
    unlimited_code = int(cfg["facts"]["unlimited_data_code"]["value"])

    # ------------------------------------------------------------ customers
    add("SUB-01", "customers", "all", "Some customers appear twice as exact copies of the same row.", "unclean",
        f["subscribers.duplicates_removed"], "drop", DS("expect duplicates"), "every customer count and rate",
        "test_clean_known_answers.py; check keys unique")
    add("SUB-02", "customers", "plan_type, region, device_tier", "Labels carry leading or trailing spaces, so one value "
        "looks like several.", "unclean", sum(padded.values()), "fix", DS("mixed formats"),
        "segment counts by plan, region and device tier", "test_labels.py")
    add("SUB-03", "customers", "contract_end", "Dates come in three formats (ISO, day/month/year with slashes, Chinese "
        "year-month-day).", "unclean", fmt_raw["day_month_year"] + fmt_raw["chinese"], "fix",
        DS("Dates written with slashes are day/month/year."), "renewal eligibility and contract status",
        "test_dates.py; check zero unparsed dates")
    add("SUB-04", "customers", "contract_end", "Slash dates where both numbers are 12 or under could be read month-first; "
        "the data sheet rule settles them as day-first, and no slash date has a second number above 12.", "unclean",
        f["subscribers.day_first_clean"]["ambiguous_either_way"], "fix", DS("Dates written with slashes are day/month/year."),
        "contract status for these customers", "test_dates.py", subtle=True)
    add("SUB-05", "customers", "data_gb", "The code %d stands for unlimited data; left as a number it distorts every "
        "average allowance." % unlimited_code, "by_design", f["subscribers.unlimited"], "fix",
        DS("In `data_gb`, 999 means unlimited."), "Data boost and Data add-on eligibility; average allowance",
        "test_golden_subscribers.py")
    add("SUB-06", "customers", "data_gb, region, device_tier", "Blank cells on different customers (%d, %d and %d); "
        "kept as the explicit category Unknown or a blank allowance, never filled in."
        % (blanks["data_gb"], blanks["region"], blanks["device_tier"]), "unclean", f["subscribers.profile_incomplete"],
        "flag", DS("missing values"), "churn by device tier if blanks were dropped", "test_golden_subscribers.py")
    add("SUB-07", "customers", "data_gb, monthly_arpu_twd, tenure_months, churn_flag", "Whole numbers are stored with a "
        "decimal point (50.0); converted to integers, counted per column, not cell by cell.", "unclean",
        f["subscribers.rows"], "fix", CW, "", "test_value_changes.py")
    add("SUB-08", "customers", "plan_type, contract_end", "Prepaid customers carry a contract end date although prepaid has "
        "no contract; kept and flagged, never read as a contract.", "unreliable", f["subscribers.prepaid_contract_end"],
        "flag", FS("Prepaid customers have no contract and no approved retention offer."), "renewal eligibility if read as a contract",
        "check info counts", subtle=True)
    add("SUB-09", "customers", "contract_end, churn_date", "Customers who left have a contract end more than 24 months after "
        "they left (gaps %s to %s days); a well-formed date that cannot be trusted, so flagged, not changed."
        % (f["subscribers.contract_end_after_leaving_gap_min"], f["subscribers.contract_end_after_leaving_gap_max"]),
        "unreliable", f["subscribers.contract_end_after_leaving"], "flag", TA, "contract-based churn signals",
        "check info counts", subtle=True)
    add("SUB-10", "customers", "contract_end, plan_type", "Of those, premium customers within 30 months may hold a real "
        "30-month device-credit contract; flagged separately so nobody calls them errors.", "unreliable",
        f["subscribers.contract_end_30_month_possible"], "flag", FS("NT$3,000 toward a new phone on a new 30-month premium contract"),
        "how many contract ends count as errors", "check info counts", subtle=True)
    add("SUB-11", "customers", "plan_type, monthly_arpu_twd, data_gb, contract_end, region, device_tier", "These hold the "
        "latest value (1 July 2026, or the last day for leavers), so a back-test as of an earlier date reads the future.",
        "unreliable", f["subscribers.active"] + f["subscribers.left"], "flag", DS("are the latest known values"),
        "any churn signal tested at a past cutoff", "test_asof.py; 02_leaky_columns.csv", subtle=True)
    add("SUB-12", "customers", "tenure_months", "Tenure counts to the customer's last day, so leavers show mechanically "
        "shorter tenure than stayers in the same window.", "unreliable", f["subscribers.left"], "flag",
        DS("Months from joining to the customer's last day as a customer"), "churn by tenure", "test_asof.py", subtle=True)
    add("SUB-13", "customers", "monthly_arpu_twd", "The lowest bill (NT$%s) appears on %d customers, all prepaid; it looks "
        "like a price floor, so kept and flagged." % (f["subscribers.lowest_bill"], f["subscribers.lowest_bill_rows"]),
        "by_design", f["subscribers.lowest_bill_rows"], "keep", TA, "", "test_clean_known_answers.py")
    add("SUB-14", "customers", "contract_end", "A blank contract end means no fixed-term contract; for renewal eligibility "
        "it counts as out of contract, not as missing.", "by_design",
        f["subscribers.date_formats_clean"]["contract_end"]["blank"], "keep",
        DS("a customer without a fixed-term contract has none"), "renewal eligibility", "test_clean_known_answers.py")
    add("SUB-15", "customers", "churn_flag, churn_date", "The two churn fields were tested against each other and agree "
        "on every row.", "checked_ok", f["subscribers.churn_fields_disagree"], "keep",
        DS("1 if the customer left between 1 January and 30 June 2026, 0 if still a customer on 1 July 2026"), "",
        "check churn fields agree")

    # ------------------------------------------------------------ notes
    npad = f["notes.padded_cells"]
    nfmt = f["notes.date_formats_raw"]
    add("TCK-01", "notes", "all", "Some notes appear twice as exact copies.", "unclean", f["notes.duplicates_removed"],
        "drop", DS("expect duplicates"), "note counts and any rate per customer", "test_clean_known_answers.py; check keys unique")
    add("TCK-02", "notes", "category, free_text_note", "Category labels and notes carry outer spaces.", "unclean",
        sum(npad.values()), "fix", DS("mixed formats"), "notes matched to saved AI outputs by hash", "test_note_hash.py")
    add("TCK-03", "notes", "date", "Dates come in three formats.", "unclean", nfmt["day_month_year"] + nfmt["chinese"],
        "fix", DS("Dates written with slashes are day/month/year."), "which notes count before a cutoff", "test_dates.py")
    add("TCK-04", "notes", "date", "Undated notes cannot be placed before or after any cutoff; kept with date_known False.",
        "unclean", f["notes.blank_dates"], "flag", CW, "the back-test at a cutoff", "check undated notes")
    add("TCK-05", "notes", "category", "Blank category; kept with category_missing True.", "unclean", f["notes.blank_categories"],
        "flag", DS("missing values"), "", "test_clean_known_answers.py")
    add("TCK-06", "notes", "free_text_note", "Blank note; kept with note_blank True (nothing to read).", "unclean",
        f["notes.blank_notes"], "flag", DS("missing values"), "the share of customers with a readable note",
        "test_clean_known_answers.py")
    add("TCK-07", "notes", "category", "The agent's category is well formatted but is not the customer's intent; "
        "the note text must be read (a later part reads it from saved AI outputs).", "unreliable",
        f["notes.rows"] - f["notes.blank_categories"], "flag", TA, "churn reasons and the early-warning flag",
        "hand-labelled sample in a later part", subtle=True)
    add("TCK-08", "notes", "free_text_note", "Scanned every note for phone-like numbers, email addresses and URLs; none found.",
        "checked_ok", sum(v for k, v in f["notes.scan_hits"].items() if k != "instruction_like"), "keep", TA, "",
        "check notes safety scans")
    add("TCK-09", "notes", "free_text_note", "Scanned every note for instruction-like text aimed at an AI; none found. "
        "Notes are data, never instructions.", "checked_ok", f["notes.scan_hits"]["instruction_like"], "keep", TA, "",
        "check notes safety scans")
    add("TCK-10", "notes", "sub_id, date", "Every note's customer is in the customer file and no note is dated after "
        "the customer left.", "checked_ok", f["notes.not_in_customer_file"] + f["notes.after_churn"], "keep",
        DS("Customer id (joins to `subscribers.csv`)"), "", "check ticket customers exist; check no ticket after churn")

    # ------------------------------------------------------------ campaigns
    cpad = f["campaigns.padded_cells"]
    seg = f["campaigns.segment_quality"]
    fit = f["campaigns.call_fit"]
    add("CMP-01", "campaigns", "channel, target_segment", "A few channel and audience labels carry outer spaces.", "unclean",
        sum(cpad.values()), "fix", DS("mixed formats"), "spend by channel", "test_labels.py")
    add("CMP-02", "campaigns", "target_segment", "Audience label blank, TBD or not yet defined.", "unreliable",
        seg.get("missing", 0), "flag", DS("Audience as the marketer described it"), "past-campaign audit", "check info counts",
        subtle=True)
    add("CMP-03", "campaigns", "target_segment", "Audience label vague (everyone, all subscribers, broad target, general "
        "customer base).", "unreliable", seg.get("vague", 0), "flag", DS("Audience as the marketer described it"),
        "past-campaign audit", "check info counts")
    add("CMP-04", "campaigns", "target_segment", "A stated label does not describe who got the message: campaigns labelled "
        "'%s' reached %d treated sample contacts, of whom %d are prepaid in the customer file."
        % (rules.SEGMENT_EXAMPLE, f["campaigns.example_treated"], f["campaigns.example_prepaid"]), "unreliable",
        f["campaigns.example_campaigns"], "flag", CW, "any segment built from target_segment", "check info counts", subtle=True)
    add("CMP-05", "campaigns", "offer, objective", "The Renewal discount, an offer for current postpaid customers, ran on "
        "win-back campaigns aimed at former customers (%s)." % ", ".join(f["campaigns.offer_misuse_ids"]), "unreliable",
        f["campaigns.offer_misuse"], "flag", FS("Retention, postpaid only"), "win-back cost per taker and the offer rules",
        "check info counts", subtle=True)
    add("CMP-06", "campaigns", "messaging_twd, sent, clicks", "Outbound call cost per number dialled is not constant "
        "(%.3f to %.3f); it fits NT$%.2f per dial plus NT$%.2f per conversation within NT$%.4f, so the per-channel rule "
        "holds in that form." % (f["campaigns.call_cost_per_send_range"][0], f["campaigns.call_cost_per_send_range"][1],
                                  fit["per_dial"], fit["per_conversation"], fit["max_residual"]), "by_design",
        f["campaigns.call_campaigns"], "keep", rules.case_document("they are the same for every campaign on a channel"),
        "call cost per contact in the pilot", "test_checks_and_tieouts.py", subtle=True)
    add("CMP-07", "campaigns", "sent, messaging_twd, holdout_pct, reach, media_twd, impressions", "Cells blank by design "
        "(paid rows: sent, messaging, holdout; owned rows: reach, media, impressions; retail: impressions); kept blank, never 0.",
        "by_design", f["campaigns.blank_by_design_cells"], "keep", DS("A column that does not apply to a row is blank"),
        "channel cost averages if blanks became 0", "check blank pattern")
    add("CMP-08", "campaigns", "spend_twd", "Spend equals media + messaging + offer + creative on every campaign.",
        "checked_ok", f["campaigns.spend_identity_bad"], "keep",
        DS("Total cost of the campaign, NT$ = `media_twd` + `messaging_twd` + `offer_twd` + `creative_twd`"), "",
        "check spend identity")
    add("CMP-09", "campaigns", "holdout_pct", "Held-back groups start in July 2025 (holdout_pct 20 on %d owned campaigns, "
        "0 on the rest); earlier campaigns have no control group." % f["campaigns.holdout_expected"], "by_design",
        f["campaigns.holdout_expected"], "keep", DS("Formosa started holding some customers back in July 2025"),
        "which campaigns support a causal claim", "check holdout_pct matches the start")

    # ------------------------------------------------------------ copy
    add("CPY-01", "copy", "body", "Bodies without the legal footer word for word (none uses the short line); a data fact "
        "for the compliance audit.", "unreliable", f["copy.without_full_footer"], "flag",
        rules.brand_guide("in full, verbatim, as the closing paragraph of the body"), "past-campaign compliance audit",
        "test_clean_known_answers.py")
    add("CPY-02", "copy", "campaign_id", "Every campaign has one copy row and one sample message file matching its channel.",
        "checked_ok", f["copy.campaigns_without_copy"] + f["copy.copy_without_campaign"] + f["copy.sample_message_mismatch"],
        "keep", DS("The file name ends in the channel"), "", "check copy and sample messages")

    # ------------------------------------------------------------ contacts
    add("CT-01", "contacts", "all", "Some contact rows appear twice as exact copies.", "unclean", f["contacts.duplicates_removed"],
        "drop", DS("expect duplicates"), "conversion rates and credited revenue", "test_clean_known_answers.py; check keys unique")
    add("CT-02", "contacts", "sub_id", "Contact rows whose customer is not in the customer file (%s); expected, because the "
        "file holds only people who were customers in 2026. Kept for treated-versus-held-back counts; they carry no "
        "customer attributes." % "; ".join("%s %d" % kv for kv in sorted(f["contacts.not_in_customer_file_by_type"].items())),
        "by_design", f["contacts.not_in_customer_file"], "flag",
        DS("A `sub_id` in the other files joins here when that person was a customer at some time from 1 January to 30 June 2026"),
        "campaign lift if dropped; eligibility analyses of old campaigns carry survivor bias", "check info counts", subtle=True)
    add("CT-03", "contacts", "contact_date", "Contacts after 31 May 2026 had not finished their 30-day tracking window "
        "(%d of them in %d held-back campaigns)." % (f["contacts.window_incomplete_held_back"], f["contacts.window_incomplete_held_back_campaigns"]),
        "by_design", f["contacts.window_incomplete"], "flag",
        DS("A campaign contact made less than 30 days before 30 June had not finished its tracking window on that date."),
        "conversion rates of May and June campaigns", "check info counts", subtle=True)
    add("CT-04", "contacts", "contact_date", "Paid rows dated outside their campaign's month: the new line's date, kept as "
        "the source says.", "by_design", f["contacts.month_mismatch"], "keep", CW, "", "check info counts")
    add("CT-05", "contacts", "contact_date, churn_date", "Owned contacts dated after the customer left, all on win-back "
        "campaigns: correct targeting of former customers.", "by_design", f["contacts.after_churn"], "keep",
        DS("`winback` (bring back a former customer)"), "", "check info counts")
    add("CT-06", "contacts", "sub_id, offer_id, conversion_date", "One purchase credited to two campaigns (%d purchases, "
        "%d rows, %d campaigns); counting both inflates credited conversions and revenue."
        % (f["contacts.duplicate_credit_purchases"], f["contacts.duplicate_credit_rows"], f["contacts.duplicate_credit_campaigns"]),
        "unreliable", f["contacts.duplicate_credit_rows"], "flag", TA, "credited conversions and revenue per campaign",
        "check info counts", subtle=True)
    add("CT-07", "contacts", "opened", "opened is blank where it cannot be measured (SMS, calls, paid and held-back rows); "
        "never filled with 0.", "by_design", f["contacts.opened_blank"], "keep",
        DS("1 if opened (LINE, Email, App Push only); blank where it cannot be measured"), "open rates", "check holdout rows untouched")
    add("CT-08", "contacts", "converted", "Held-back customers who converted anyway: the baseline a campaign is measured against.",
        "by_design", f["contacts.holdout_converted"], "keep", DS("Some customers buy even without a campaign."),
        "caused conversions", "check info counts")
    add("CT-09", "contacts", "converted, offer_redeemed", "Converted rows that did not redeem the offer; no redeemed row "
        "failed to convert.", "by_design", f["contacts.converted_not_redeemed"], "keep",
        DS("1 if the customer used the campaign's offer"), "offer cost per taker", "check info counts")
    add("CT-10", "contacts", "group, contact_date", "Held-back customers treated by another owned campaign within 30 days "
        "(%d of %d, %.2f%%) at the same rate as treated customers in the same campaigns (%d of %d, %.2f%%): balanced "
        "background exposure, no bias." % (f["contacts.holdout_exposed"], f["contacts.holdout_rows"],
                                           100 * f["contacts.holdout_exposed_rate"], f["contacts.treated_exposed"],
                                           f["contacts.treated_in_held_back_rows"], 100 * f["contacts.treated_exposed_rate"]),
        "checked_ok", f["contacts.holdout_exposed"], "keep", CW, "", "check holdout exposure balance", subtle=True)
    add("CT-11", "contacts", "delivered, opened, clicked, offer_redeemed, attribution", "No held-back row was delivered, "
        "opened, clicked or redeemed, and every one is attributed holdout_same_window.", "checked_ok", 0, "keep",
        DS("blank for holdout and paid rows"), "", "check holdout rows untouched")
    add("CT-12", "contacts", "conversion_date, join_month_est", "Paid new lines whose customer's estimated join month is "
        "two or more months before the conversion month (weak evidence: the join month is an estimate).", "unreliable",
        f["contacts.paid_joined_two_months_before"], "flag", TA, "cost per new line", "check info counts")
    add("CT-13", "contacts", "objective, churn_date", "Win-back contacts sent to people who were still customers on the "
        "contact date (by estimated join month and churn date).", "unreliable", f["contacts.winback_to_current_customers"],
        "flag", TA, "win-back audience rules", "check info counts")
    add("CT-14", "contacts", "sent, group", "Sent over treated sample contacts is about 130 on every owned campaign, "
        "which supports scaling the sample by 1 in 130.", "checked_ok", 0, "keep", FS("random sample of about 1 in 130"),
        "", "check sent over treated sample per campaign")

    # ------------------------------------------------------------ not in the data at all
    add("MISSING-01", "customers", "consent", "No per-customer consent flag per channel; only channel shares in the fact sheet.",
        "missing", 0, "keep", FS("Use these shares to plan how many customers each channel can reach."),
        "reach per channel is planned from shares, not per customer", "")
    add("MISSING-02", "customers", "usage", "No usage data (minutes, data used); data_gb is the allowance, not the use.",
        "missing", 0, "keep", DS("Monthly data allowance in GB (999 = unlimited)"), "upsell targeting rests on allowance and notes", "")
    add("MISSING-03", "customers", "churn_flag", "No split between leaving by choice and non-payment.", "missing", 0, "keep",
        rules.client_answer(1), "the share of churn a retention offer can address (stated as a sensitivity)", "")
    add("MISSING-04", "customers", "plan_type, contract_end", "No history of plan or contract; latest values only.", "missing",
        0, "keep", DS("Earlier values are not kept."), "any back-test of plan or contract signals", "")
    return reg
