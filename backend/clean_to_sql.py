#!/usr/bin/env python3
"""Formosa Telecom: initialize SQLite once, then append events and UPSERT subscriber profiles.

Usage:
    pip install pandas
    python backend/clean_to_sql.py --data-dir ./data

Initial run creates DB and cleaned CSVs. Later runs UPSERT subscriber profiles and INSERT new event IDs.
Use --new-notes new_support_notes.csv for subsequent note-only updates.
For other new file types, use --import-file FILE --table TABLE.
Or place batches under ./data/incoming/ named support_tickets_YYYYMMDD.csv
(or another table prefix); the normal command automatically finds them.
Unchanged source files are skipped using an import ledger. Never edits raw CSVs.

Data note: campaign_contacts can reference historical/new sub_ids not present in
subscribers.csv. To avoid losing them, ALL observed IDs have a row in the
customer_ids key registry; subscriber profiles remain restricted to 2026 sample.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import os
import re
import sqlite3
from pathlib import Path

import pandas as pd

FILE_STEMS = (
    'subscribers', 'support_tickets', 'campaigns', 'campaign_copy', 'campaign_contacts'
)
PRIMARY_KEYS = {
    'subscribers': 'sub_id',
    'support_tickets': 'ticket_id',
    'campaigns': 'campaign_id',
    'campaign_copy': 'campaign_id',
    'campaign_contacts': 'contact_id',
}
DATE_FIELDS = {
    'subscribers': ('contract_end', 'churn_date'),
    'support_tickets': ('date',),
    'campaigns': (),
    'campaign_copy': (),
    'campaign_contacts': ('contact_date', 'conversion_date'),
}
NUMERIC_FIELDS = {
    'subscribers': ('monthly_arpu_twd', 'tenure_months', 'data_gb', 'churn_flag'),
    'support_tickets': (),
    'campaigns': (
        'spend_twd', 'media_twd', 'messaging_twd', 'offer_twd',
        'creative_twd', 'sent', 'reach', 'clicks', 'conversions',
        'revenue_twd', 'launched_days_after_brief', 'impressions', 'holdout_pct',
    ),
    'campaign_copy': (),
    'campaign_contacts': ('delivered', 'opened', 'clicked', 'converted', 'offer_redeemed', 'revenue_twd'),
}
OWNED_CHANNELS = {'SMS', 'LINE', 'Email', 'App Push', 'Outbound Call'}
PAID_CHANNELS = {'Meta Ads', 'Google Search', 'LINE Ads', 'Retail Promotion'}
FULL_LEGAL = (
    'Plan details are governed by the formal contract and the latest published notice. '
    'Actual rates, offers, and terms of use are subject to the official website or '
    'in-store notice and may change without prior notification. For details, '
    'call 0800-XXX-XXX or visit a Formosa Telecom store.'
)
SHORT_LEGAL = 'Terms and conditions: formosa-telecom.example/terms'

# SQL dates use ISO TEXT (YYYY-MM-DD). Binary flags use SQLite INTEGER 0/1.
SCHEMA_SQL = r'''
PRAGMA foreign_keys = ON;

CREATE TABLE customer_ids (
    sub_id TEXT PRIMARY KEY
);

CREATE TABLE subscribers (
    sub_id TEXT PRIMARY KEY REFERENCES customer_ids(sub_id),
    plan_type TEXT NOT NULL,
    monthly_arpu_twd INTEGER,
    tenure_months INTEGER,
    data_gb INTEGER,
    contract_end TEXT,
    region TEXT,
    device_tier TEXT,
    churn_flag INTEGER NOT NULL CHECK (churn_flag IN (0, 1)),
    churn_date TEXT,
    profile_incomplete INTEGER NOT NULL CHECK (profile_incomplete IN (0, 1)),
    is_postpaid INTEGER NOT NULL CHECK (is_postpaid IN (0, 1)),
    excluded_from_pilot_plan INTEGER NOT NULL CHECK (excluded_from_pilot_plan IN (0, 1)),
    unlimited_data INTEGER NOT NULL CHECK (unlimited_data IN (0, 1))
);

CREATE TABLE support_tickets (
    ticket_id TEXT PRIMARY KEY,
    sub_id TEXT NOT NULL REFERENCES customer_ids(sub_id),
    date TEXT,
    category TEXT,
    free_text_note TEXT,
    note_review_status TEXT
);

CREATE TABLE campaigns (
    campaign_id TEXT PRIMARY KEY,
    month TEXT NOT NULL,
    objective TEXT NOT NULL,
    target_segment TEXT,
    channel TEXT NOT NULL,
    channel_type TEXT NOT NULL CHECK (channel_type IN ('owned','paid')),
    offer TEXT,
    spend_twd INTEGER,
    media_twd INTEGER,
    messaging_twd INTEGER,
    offer_twd INTEGER,
    creative_twd INTEGER,
    sent INTEGER,
    reach INTEGER,
    clicks INTEGER,
    conversions INTEGER,
    revenue_twd INTEGER,
    launched_days_after_brief INTEGER,
    impressions INTEGER,
    holdout_pct INTEGER
);

CREATE TABLE campaign_copy (
    campaign_id TEXT PRIMARY KEY REFERENCES campaigns(campaign_id),
    headline TEXT,
    body TEXT,
    cta TEXT
);

CREATE TABLE campaign_contacts (
    contact_id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(campaign_id),
    sub_id TEXT NOT NULL REFERENCES customer_ids(sub_id),
    "group" TEXT NOT NULL CHECK ("group" IN ('treatment','holdout')),
    contact_date TEXT,
    channel TEXT NOT NULL,
    delivered INTEGER CHECK (delivered IN (0, 1) OR delivered IS NULL),
    opened INTEGER CHECK (opened IN (0, 1) OR opened IS NULL),
    clicked INTEGER CHECK (clicked IN (0, 1) OR clicked IS NULL),
    converted INTEGER NOT NULL CHECK (converted IN (0, 1)),
    conversion_date TEXT,
    offer_redeemed INTEGER CHECK (offer_redeemed IN (0, 1) OR offer_redeemed IS NULL),
    revenue_twd INTEGER,
    attribution TEXT,
    subscriber_in_2026_sample INTEGER NOT NULL CHECK (subscriber_in_2026_sample IN (0, 1)),
    conversion_lag_days INTEGER
);

CREATE INDEX idx_tickets_sub_date ON support_tickets(sub_id, date);
CREATE INDEX idx_contacts_campaign ON campaign_contacts(campaign_id);
CREATE INDEX idx_contacts_sub_date ON campaign_contacts(sub_id, contact_date);
CREATE INDEX idx_contacts_channel_group ON campaign_contacts(channel, "group");
CREATE INDEX idx_subscribers_plan ON subscribers(plan_type);
CREATE INDEX idx_campaigns_objective_channel ON campaigns(objective, channel);

-- JOIN data on demand. Note subscriber fields reflect latest/last-known values,
-- not the historical values at campaign contact time.
CREATE VIEW v_contact_campaigns AS
SELECT r.*, c.month AS campaign_month, c.objective AS campaign_objective,
       c.channel_type AS campaign_channel_type, c.offer AS campaign_offer
FROM campaign_contacts r
JOIN campaigns c ON c.campaign_id = r.campaign_id;

-- Open rate applies only to measurable owned treatment channels.
-- Denominator is delivered contacts (not all sent, not SMS/holdout/paid).
CREATE VIEW v_open_rate_by_channel AS
SELECT channel,
       COUNT(*) AS delivered_contacts,
       SUM(CASE WHEN opened = 1 THEN 1 ELSE 0 END) AS opened_contacts,
       ROUND(100.0 * SUM(CASE WHEN opened = 1 THEN 1 ELSE 0 END) / COUNT(*), 2) AS open_rate_pct
FROM campaign_contacts
WHERE "group" = 'treatment'
  AND channel IN ('Email', 'LINE', 'App Push')
  AND delivered = 1
  AND opened IS NOT NULL
GROUP BY channel;
'''

# Explicit table columns prevent an accidental inclusion of audit/debug labels.
TABLE_COLUMNS = {
    'subscribers': [
        'sub_id','plan_type','monthly_arpu_twd','tenure_months','data_gb',
        'contract_end','region','device_tier','churn_flag','churn_date',
        'profile_incomplete','is_postpaid','excluded_from_pilot_plan','unlimited_data',
    ],
    'support_tickets': [
        'ticket_id','sub_id','date','category','free_text_note','note_review_status',
    ],
    'campaigns': [
        'campaign_id','month','objective','target_segment','channel','channel_type',
        'offer','spend_twd','media_twd','messaging_twd','offer_twd','creative_twd',
        'sent','reach','clicks','conversions','revenue_twd','launched_days_after_brief',
        'impressions','holdout_pct',
    ],
    'campaign_copy': ['campaign_id','headline','body','cta'],
    'campaign_contacts': [
        'contact_id','campaign_id','sub_id','group','contact_date','channel',
        'delivered','opened','clicked','converted','conversion_date','offer_redeemed',
        'revenue_twd','attribution','subscriber_in_2026_sample','conversion_lag_days',
    ],
}


def locate_raw(folder: Path, stem: str) -> Path:
    exact = folder / f'{stem}.csv'
    if exact.is_file():
        return exact
    choices = [p for p in folder.glob(f'{stem}*.csv')
               if re.fullmatch(re.escape(stem) + r'\(\d+\)\.csv', p.name)]
    if not choices:
        raise FileNotFoundError(f'Missing input: {stem}.csv (or {stem}(N).csv) in {folder}')
    return max(choices, key=lambda p:int(re.search(r'\((\d+)\)\.csv$', p.name).group(1)))


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def parse_dates(series: pd.Series) -> pd.Series:
    normalized = (series.str.replace('年','-',regex=False)
                       .str.replace('月','-',regex=False)
                       .str.replace('日','',regex=False))
    result = pd.to_datetime(normalized, format='%Y-%m-%d', errors='coerce')
    slash = series.str.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}', na=False)
    if slash.any():
        result.loc[slash] = pd.to_datetime(series.loc[slash], format='%d/%m/%Y', errors='coerce')
    return result


def clean_base(name: str, path: Path) -> tuple[pd.DataFrame, int]:
    df = pd.read_csv(path, dtype='string', keep_default_na=False, encoding='utf-8-sig')
    raw_rows = len(df)
    for col in df.columns:
        df[col] = df[col].str.strip().replace('', pd.NA)
    df = df.drop_duplicates(keep='first').reset_index(drop=True)
    pk = PRIMARY_KEYS[name]
    if df[pk].isna().any() or df[pk].duplicated().any():
        raise ValueError(f'{name}: missing or conflicting primary key {pk}')
    for col in DATE_FIELDS[name]:
        before = df[col]
        parsed = parse_dates(before)
        if (before.notna() & parsed.isna()).any():
            raise ValueError(f'{name}.{col}: unparseable nonempty dates')
        df[col] = parsed.dt.strftime('%Y-%m-%d').astype('string')
    for col in NUMERIC_FIELDS[name]:
        parsed = pd.to_numeric(df[col], errors='coerce')
        if (df[col].notna() & parsed.isna()).any():
            raise ValueError(f'{name}.{col}: unparseable nonempty numbers')
        # All numeric values are integer amounts/counts/flags for the supplied data.
        # Fail loudly if a future dataset introduces non-integer values.
        if ((parsed.dropna().astype(float) % 1) != 0).any():
            raise ValueError(f'{name}.{col}: fractional values require a schema review')
        df[col] = parsed.astype('Int64')
    return df, raw_rows


def clean_all(data_dir: Path, new_notes: Path | None = None) -> tuple[dict[str, pd.DataFrame], list[dict]]:
    tables = {}
    audit = []
    for name in FILE_STEMS:
        tables[name], original_count = clean_base(name, locate_raw(data_dir,name))
        audit.append({'dataset':name,'check':'row_count', 'before':original_count,
                      'after':len(tables[name]),'affected':original_count-len(tables[name]),
                      'handling':'Exact duplicate rows removed'})

    # Optional new support notes with exactly the same input columns.
    # No AI call: note_review_status will be 'unprocessed' or 'unknown'.
    if new_notes is not None:
        new_frame, new_raw_count = clean_base('support_tickets', new_notes)
        existing = tables['support_tickets']
        if list(existing.columns) != list(new_frame.columns):
            raise ValueError('New support-notes columns differ from support_tickets.csv')
        combined = pd.concat([existing, new_frame], ignore_index=True).drop_duplicates()
        if combined['ticket_id'].isna().any() or combined['ticket_id'].duplicated().any():
            raise ValueError('New notes contain conflicting ticket_ids; manual reconciliation required')
        added = len(combined) - len(existing)
        tables['support_tickets'] = combined.reset_index(drop=True)
        audit.append({'dataset':'support_tickets','check':'new_notes_ingested',
                      'before':len(existing), 'after':len(combined), 'affected':added,
                      'handling':f'Accepted {added} unique new records from {new_raw_count} input rows'})

    s = tables['subscribers']
    s['data_gb'] = s['data_gb'].astype('Int64')
    s['profile_incomplete'] = s[['data_gb','region','device_tier']].isna().any(axis=1)
    s['region'] = s['region'].fillna('Unknown')
    s['device_tier'] = s['device_tier'].fillna('Unknown')
    s['is_postpaid'] = s['plan_type'].isin(['postpaid_basic','postpaid_premium'])
    s['excluded_from_pilot_plan'] = s['plan_type'].isin(['family','business'])
    s['unlimited_data'] = s['data_gb'].eq(999).fillna(False).astype(bool)

    t = tables['support_tickets']
    # Note is not AI-classified yet; new notes can be unprocessed or unknown.
    t['note_review_status'] = t['free_text_note'].notna().map({True:'unprocessed',False:'unknown'})

    c = tables['campaigns']
    cost_cols = ['media_twd','messaging_twd','offer_twd','creative_twd']
    cost_diff = c['spend_twd'] - c[cost_cols].fillna(0).sum(axis=1)
    bad_cost = int(cost_diff.ne(0).fillna(True).sum())
    audit.append({'dataset':'campaigns','check':'spend_total_mismatches','before':len(c),
                  'after':len(c),'affected':bad_cost,'handling':'Checked, no spend values overwritten'})
    type_ok = ((c['channel_type'].eq('owned') & c['channel'].isin(OWNED_CHANNELS)) |
               (c['channel_type'].eq('paid') & c['channel'].isin(PAID_CHANNELS)))
    audit.append({'dataset':'campaigns','check':'invalid_channel_types','before':len(c),
                  'after':len(c),'affected':int((~type_ok).sum()),
                  'handling':'Checked, no channel values overwritten'})

    p = tables['campaign_copy']
    footer_full = p['body'].fillna('').str.contains(FULL_LEGAL, regex=False)
    footer_short = p['body'].fillna('').str.contains(SHORT_LEGAL, regex=False)
    audit.append({'dataset':'campaign_copy','check':'body_missing_exact_full_footer',
                  'before':len(p),'after':len(p), 'affected':int((~footer_full).sum()),
                  'handling':'For review only: SMS/LINE may use a short footer; check actual final message'})
    audit.append({'dataset':'campaign_copy','check':'body_missing_both_footer_variants',
                  'before':len(p),'after':len(p),'affected':int((~(footer_full|footer_short)).sum()),
                  'handling':'For review only; copy body alone is not always the full customer-facing piece'})

    r = tables['campaign_contacts']
    r['subscriber_in_2026_sample'] = r['sub_id'].isin(set(s['sub_id'].dropna()))
    camp_lookup = c.set_index('campaign_id')
    exists = r['campaign_id'].isin(set(c['campaign_id'].dropna()))
    audit.append({'dataset':'campaign_contacts','check':'invalid_campaign_ids','before':len(r),
                  'after':len(r),'affected':int((~exists).sum()),
                  'handling':'Foreign key enforced in SQL; invalid IDs fail import'})
    expected_channel = r['campaign_id'].map(camp_lookup['channel'])
    audit.append({'dataset':'campaign_contacts','check':'campaign_channel_mismatches',
                  'before':len(r),'after':len(r),
                  'affected':int((r['channel'] != expected_channel).fillna(False).sum()),
                  'handling':'Audit only; no redundant flag column'})
    expected_month = r['campaign_id'].map(camp_lookup['month'])
    month_mismatch = (r['contact_date'].str[:7] != expected_month).fillna(False)
    audit.append({'dataset':'campaign_contacts','check':'campaign_month_mismatches',
                  'before':len(r),'after':len(r),'affected':int(month_mismatch.sum()),
                  'handling':'Retain source date; audit only'})
    audit.append({'dataset':'campaign_contacts','check':'historical_contacts_without_2026_profile',
                  'before':len(r),'after':len(r),'affected':int((~r['subscriber_in_2026_sample']).sum()),
                  'handling':'Retain contact and source sub_id; join via customer_ids registry'})
    r['conversion_lag_days'] = (
        pd.to_datetime(r['conversion_date'], errors='coerce')
        - pd.to_datetime(r['contact_date'], errors='coerce')
    ).dt.days.astype('Int64')

    # 'opened' on SMS/calls/paid/holdout is intentionally missing (not zero).
    measurable = r['group'].eq('treatment') & r['channel'].isin(['Email','LINE','App Push'])
    unexpected_missing_opened = int((measurable & r['opened'].isna()).sum())
    audit.append({'dataset':'campaign_contacts','check':'missing_opened_on_measurable_treatment',
                  'before':len(r),'after':len(r),'affected':unexpected_missing_opened,
                  'handling':'Review if nonzero; no missing opened value is forced to zero'})
    audit.append({'dataset':'campaign_contacts','check':'structurally_unavailable_opened',
                  'before':len(r),'after':len(r),
                  'affected':int((~measurable & r['opened'].isna()).sum()),
                  'handling':'Keep as SQL NULL (not applicable), never impute 0'})

    # Before/after value-level audit. These counts measure CELLS, not rows.
    # In particular, a reduction in missing numeric cells can come from deduplication,
    # and missing categorical cells are represented by 'Unknown' (not inferred values).
    for name in FILE_STEMS:
        original = pd.read_csv(locate_raw(data_dir,name), dtype='string',
                               keep_default_na=False, encoding='utf-8-sig')
        cleaned = tables[name]
        common = [col for col in original.columns if col in cleaned.columns]
        whitespace_before = sum(int((original[col] != original[col].str.strip()).sum())
                                for col in common)
        whitespace_after = sum(int((cleaned[col].astype('string').notna() &
                                    cleaned[col].astype('string').ne(
                                        cleaned[col].astype('string').str.strip())).fillna(False).sum())
                               for col in common)
        audit.append({'dataset':name,'check':'leading_trailing_whitespace_cells',
                      'before':whitespace_before,'after':whitespace_after,
                      'affected':whitespace_before-whitespace_after,
                      'handling':'Trimmed leading/trailing whitespace; count is cells, not rows'})
        for date_field in DATE_FIELDS[name]:
            raw_token = original[date_field].str.strip()
            raw_non_iso = raw_token.ne('') & ~raw_token.str.fullmatch(r'\d{4}-\d{2}-\d{2}',na=False)
            clean_token = cleaned[date_field].astype('string')
            clean_non_iso = clean_token.notna() & ~clean_token.str.fullmatch(
                r'\d{4}-\d{2}-\d{2}',na=False)
            audit.append({'dataset':name,'check':f'non_iso_dates:{date_field}',
                          'before':int(raw_non_iso.sum()),'after':int(clean_non_iso.sum()),
                          'affected':int(raw_non_iso.sum())-int(clean_non_iso.sum()),
                          'handling':'Date standardization; includes raw duplicate rows in before count'})
        monitored = {
            'subscribers':['data_gb','region','device_tier'],
            'support_tickets':['date','category','free_text_note'],
        }.get(name,[])
        for field in monitored:
            raw_missing = int(original[field].str.strip().eq('').sum())
            clean_missing = int(cleaned[field].isna().sum())
            explanation = ('Missing categorical values labeled Unknown' if field in ('region','device_tier')
                           else 'Missing preserved; count may fall after deduplication')
            audit.append({'dataset':name,'check':f'missing_values:{field}',
                          'before':raw_missing,'after':clean_missing,
                          'affected':raw_missing-clean_missing,'handling':explanation})

    # Validate schema columns exactly, with no audit-only/debug fields.
    for name, df in tables.items():
        if set(df.columns) != set(TABLE_COLUMNS[name]):
            raise ValueError(f'{name} schema mismatch: expected {TABLE_COLUMNS[name]}, got {list(df.columns)}')
        tables[name] = df[TABLE_COLUMNS[name]]
    return tables, audit


def db_rows(frame: pd.DataFrame):
    # pandas NA/NaN -> Python None -> SQL NULL; booleans -> 0/1.
    for row in frame.itertuples(index=False, name=None):
        yield tuple(
            None if pd.isna(v) else int(v) if isinstance(v, (bool,)) or type(v).__name__ in ('bool_',) else
            int(v) if type(v).__name__.startswith(('int','uint')) else v
            for v in row
        )


def insert_frame(connection: sqlite3.Connection, name: str, frame: pd.DataFrame) -> None:
    columns = TABLE_COLUMNS[name]
    statement = (f'INSERT INTO "{name}" (' + ','.join(f'"{x}"' for x in columns)
                 + ') VALUES (' + ','.join('?' for _ in columns) + ')')
    connection.executemany(statement, db_rows(frame))


def build_database(tables: dict[str, pd.DataFrame], path: Path) -> dict[str, int]:
    """Build a validated SQLite file and safely replace the previous version.

    Windows does not allow replacing a SQLite file while it is open. Crucially,
    sqlite3.Connection's context manager commits/rolls back but DOES NOT close
    the connection. Using contextlib.closing ensures the temporary .building
    database is closed before os.replace is attempted.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix('.db.building')
    if tmp_path.exists():
        try:
            tmp_path.unlink()
        except PermissionError as exc:
            raise RuntimeError(
                f'Cannot remove the previous temporary database: {tmp_path}\n'
                'Close SQLite viewers, VS Code SQLite extensions, and Jupyter '
                'database connections, then retry.'
            ) from exc

    try:
        # closing() is essential: "with sqlite3.connect(...)" alone does NOT
        # close the file handle when the block exits (especially on Windows).
        with closing(sqlite3.connect(tmp_path)) as con:
            con.execute('PRAGMA foreign_keys = ON')
            con.executescript(SCHEMA_SQL)
            keys = sorted(set().union(*(set(tables[n]['sub_id'].dropna()) for n in (
                'subscribers', 'support_tickets', 'campaign_contacts'
            ))))
            con.executemany(
                'INSERT INTO customer_ids(sub_id) VALUES (?)',
                ((key,) for key in keys)
            )
            for name in FILE_STEMS:
                insert_frame(con, name, tables[name])

            foreign_key_errors = con.execute('PRAGMA foreign_key_check').fetchall()
            if foreign_key_errors:
                raise ValueError(f'SQLite foreign_key_check failed: {foreign_key_errors[:5]}')
            integrity = con.execute('PRAGMA integrity_check').fetchone()[0]
            if integrity != 'ok':
                raise ValueError(f'SQLite integrity_check: {integrity}')
            counts = {
                n: con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]
                for n in ('customer_ids',) + FILE_STEMS
            }
            if not all(counts[n] == len(tables[n]) for n in FILE_STEMS):
                raise ValueError('SQL row counts differ from cleaned DataFrame row counts')
            con.commit()
        # The temporary DB is now fully closed on every platform.
        try:
            os.replace(tmp_path, path)
        except PermissionError as exc:
            raise RuntimeError(
                f'Windows cannot replace the existing database: {path}\n'
                'The old database is still safe. Close any SQLite/database viewer '
                'and Python/Jupyter connection using it, then run again. '
                'Alternatively, use --out-dir ./outputs_new to write a new DB.'
            ) from exc
        return counts
    finally:
        # Do not mask the real failure with another WinError during cleanup.
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except PermissionError:
                print(
                    'WARNING: Temporary SQLite file is still locked: '
                    f'{tmp_path}. Close programs using it and delete it later.'
                )


# ================= Incremental database ingestion =================
# Existing database is never rebuilt; subscriber profiles can be UPSERTed.
# Historical event rows and manually reviewed note labels remain protected.
from datetime import datetime, timezone

SUPPORT_LABELS = (
    'cancel_mention', 'cancel_intent', 'competitor_mention', 'price_complaint',
    'network_issue', 'billing_issue', 'device_issue', 'device_interest',
    'upgrade_interest', 'downgrade_interest', 'data_need', 'roaming_need',
)
KNOWN_SUPPORT_CATEGORIES = {
    'billing', 'cancel_inquiry', 'coverage', 'device',
    'plan_change', 'roaming', 'other',
}

SUPPORT_LABEL_SCHEMA = '''
CREATE TABLE IF NOT EXISTS support_note_labels (
    ticket_id TEXT PRIMARY KEY REFERENCES support_tickets(ticket_id),
    category_normalized TEXT,
    note_text_clean TEXT,
    cancel_mention INTEGER CHECK (cancel_mention IN (0,1) OR cancel_mention IS NULL),
    cancel_intent INTEGER CHECK (cancel_intent IN (0,1) OR cancel_intent IS NULL),
    competitor_mention INTEGER CHECK (competitor_mention IN (0,1) OR competitor_mention IS NULL),
    price_complaint INTEGER CHECK (price_complaint IN (0,1) OR price_complaint IS NULL),
    network_issue INTEGER CHECK (network_issue IN (0,1) OR network_issue IS NULL),
    billing_issue INTEGER CHECK (billing_issue IN (0,1) OR billing_issue IS NULL),
    device_issue INTEGER CHECK (device_issue IN (0,1) OR device_issue IS NULL),
    device_interest INTEGER CHECK (device_interest IN (0,1) OR device_interest IS NULL),
    upgrade_interest INTEGER CHECK (upgrade_interest IN (0,1) OR upgrade_interest IS NULL),
    downgrade_interest INTEGER CHECK (downgrade_interest IN (0,1) OR downgrade_interest IS NULL),
    data_need INTEGER CHECK (data_need IN (0,1) OR data_need IS NULL),
    roaming_need INTEGER CHECK (roaming_need IN (0,1) OR roaming_need IS NULL),
    needs_review INTEGER NOT NULL CHECK (needs_review IN (0,1)),
    review_reason TEXT,
    label_source TEXT NOT NULL,
    review_status TEXT NOT NULL,
    labeled_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_support_label_review ON support_note_labels(needs_review,review_status);
CREATE VIEW IF NOT EXISTS v_support_tickets_labeled AS
SELECT t.*, l.category_normalized, l.note_text_clean,
       l.cancel_mention, l.cancel_intent, l.competitor_mention, l.price_complaint,
       l.network_issue, l.billing_issue, l.device_issue, l.device_interest,
       l.upgrade_interest, l.downgrade_interest, l.data_need, l.roaming_need,
       l.needs_review, l.review_reason, l.label_source, l.review_status
FROM support_tickets t LEFT JOIN support_note_labels l USING (ticket_id);
'''

# Literal evidence, NOT a validated NLP model. A positive label is a candidate
# signal; lack of regex matches should not be interpreted as clinical certainty.
NOTE_RULES = {
    'cancel_mention': r'\b(cancel(?:lation|led|ing)?|terminat(?:e|ion)|disconnect|deactivat(?:e|ion)|close (?:my |the |their )?(?:account|line|number)|shut (?:down|off) (?:my |the )?(?:line|account))\b',
    'cancel_intent': r'\b(?:want(?:s|ed)? to|ask(?:s|ed)? to|request(?:s|ed)? to|ready to|intend(?:s|ed)? to|plan(?:s|ned)? to|consider(?:s|ed|ing)?|thinking (?:about|of))\s+(?:cancel(?:ling)?|terminat(?:e|ing)|disconnect|deactivat(?:e|ing)|leave|switch(?:ing)?|close (?:my |the |their )?(?:account|line|number))\b|\b(?:want(?:s)? out|ready to leave|switch(?:ing)? (?:to|over to) (?:another|a rival)|port(?:ing)? (?:out|number out))\b',
    'competitor_mention': r'\b(?:rival|competitor|another (?:provider|operator|carrier|network)|other (?:provider|operator|carrier)|switch(?:ing)? (?:to|over to) (?:another|a rival)|port(?:ing)? (?:out|the number))\b',
    'price_complaint': r'\b(?:too expensive|overpriced|(?:bill|price|charge|cost) (?:is |was |has become )?(?:too |very )?(?:high|expensive)|higher than (?:usual|before|expected)|price has gone up|monthly charge keeps creeping|not getting what they pay|can(?:not|\x27t) afford|unfair charge|overcharg(?:e|ed)|bill keeps (?:going|creeping) up)\b',
    'network_issue': r'\b(?:poor (?:coverage|signal|reception)|weak signal|no (?:signal|coverage|reception)|signal drop|dropout|dead zone|call(?:s)? break up|call(?:s)? drop|slow (?:data|internet|connection)|network (?:issue|problem|outage)|unusable (?:data|coverage)|connection (?:issue|problem))\b',
    'billing_issue': r'\b(?:bill(?:ing)?|invoice|payment|charged|charge|statement|direct debit|autopay|credit balance|refund)\b',
    'device_issue': r'\b(?:battery drain|cracked screen|broken (?:phone|handset)|(?:handset|device|phone) (?:won(?:\x27t|t)|not|doesn(?:\x27t|t)) (?:work|charge|start)|faulty (?:phone|device|handset)|phone overheats|screen (?:crack|broken))\b',
    'device_interest': r'\b(?:new (?:phone|device|handset)|trade.in|device credit|upgrade (?:my |the )?(?:phone|device)|handset (?:deal|offer))\b',
    'upgrade_interest': r'\b(?:upgrad(?:e|ing)|move (?:up|to a higher) (?:a )?(?:tier|plan)|more (?:minutes|data|gb)|higher (?:plan|tier)|premium plan|better plan)\b',
    'downgrade_interest': r'\b(?:downgrad(?:e|ing)|move down (?:a |one )?tier|lower (?:tier|plan)|cheaper (?:plan|package)|reduce (?:my |their |the )?(?:monthly bill|plan cost)|switch to (?:a )?(?:cheaper|basic) (?:plan|package))\b',
    'data_need': r'\b(?:data cap|data limit|run(?:ning)? out of data|ran out of data|more data|extra (?:data|gb)|additional (?:data|gb)|data add.on|throttl(?:e|ed|ing)|(?:increase|raise) (?:my |their )?data allowance)\b',
    'roaming_need': r'\b(?:roaming|abroad|overseas|travel(?:l)?ing (?:to|abroad|overseas)|international (?:data|pass|trip)|foreign country|data abroad)\b',
}
NOTE_REGEX = {k: re.compile(v, flags=re.I) for k, v in NOTE_RULES.items()}
NEGATED_CANCEL = re.compile(
    r'\b(?:do(?:es)? not|don\x27t|doesn\x27t|not|never|no longer)\s+(?:want|plan|intend|wish|need)\s+to\s+(?:cancel|leave|switch|terminate|close)\b',
    flags=re.I,
)


def derive_support_labels(ticket_id, category, note, date):
    category_clean = re.sub(r'[\s\-]+', '_', str(category or '').strip().lower()) or None
    note_clean = re.sub(r'\s+', ' ', str(note).strip()) if note is not None else None
    note_clean = note_clean or None
    signals = {label: None for label in SUPPORT_LABELS}
    reasons = []
    if note_clean is None:
        reasons.append('missing_note')
    else:
        signals = {label: int(bool(pattern.search(note_clean))) for label, pattern in NOTE_REGEX.items()}
        if NEGATED_CANCEL.search(note_clean):
            # Never silently claim intent when cancellation appears negated.
            signals['cancel_intent'] = None
            reasons.append('possible_negated_cancellation')
        elif signals['cancel_intent'] and not (signals['cancel_mention'] or signals['competitor_mention']):
            # Catch overly broad phrases in the simple rule set.
            reasons.append('verify_cancellation_intent')
    if category_clean not in KNOWN_SUPPORT_CATEGORIES:
        reasons.append('missing_or_unknown_category')
    if date is None:
        reasons.append('missing_date')
    if note_clean and category_clean == 'other' and any(signals.get(x) == 1 for x in
        ('cancel_intent', 'competitor_mention', 'price_complaint', 'roaming_need', 'upgrade_interest')):
        reasons.append('other_category_with_actionable_signal')
    # This is a review hint, not a claim that the original category is wrong.
    review_status = ('unknown' if note_clean is None else
                     'needs_review' if reasons else 'auto_labeled')
    return (ticket_id, category_clean, note_clean, *[signals[x] for x in SUPPORT_LABELS],
            int(bool(reasons)), ';'.join(reasons) if reasons else None,
            'rules_v1', review_status,
            datetime.now(timezone.utc).isoformat(timespec='seconds'))


def ensure_support_labels(con: sqlite3.Connection, setup_schema: bool = True) -> int:
    # Schema creation runs only BEFORE starting an explicit import transaction.
    # executescript() implicitly commits an active transaction, so it must never
    # run in the middle of append operations.
    if setup_schema:
        con.executescript(SUPPORT_LABEL_SCHEMA)
    col_names = ('ticket_id','category_normalized','note_text_clean',*SUPPORT_LABELS,
                 'needs_review','review_reason','label_source','review_status','labeled_at')
    sql = ('INSERT OR IGNORE INTO support_note_labels (' +
           ','.join(f'"{col}"' for col in col_names) + ') VALUES (' +
           ','.join('?' for _ in col_names) + ')')
    rows = con.execute('''
        SELECT t.ticket_id, t.category, t.free_text_note, t.date
        FROM support_tickets AS t
        LEFT JOIN support_note_labels AS l ON l.ticket_id=t.ticket_id
        WHERE l.ticket_id IS NULL
    ''').fetchall()
    if rows:
        con.executemany(sql, (derive_support_labels(*r) for r in rows))
    return len(rows)


def clean_import_file(name: str, path: Path, con: sqlite3.Connection) -> pd.DataFrame:
    """Clean a single new CSV using original parser; derive schema fields safely."""
    raw, _ = clean_base(name, path)
    required = {
        'support_tickets': {'ticket_id','sub_id','date','category','free_text_note'},
        'subscribers': {'sub_id','plan_type','monthly_arpu_twd','tenure_months','data_gb','contract_end',
                        'region','device_tier','churn_flag','churn_date'},
    }
    for field in required.get(name, set()):
        if field not in raw.columns:
            raise ValueError(f'{path}: missing required column {field!r}')
    if name == 'support_tickets':
        raw['note_review_status'] = raw['free_text_note'].notna().map({True:'unprocessed',False:'unknown'})
    elif name == 'subscribers':
        raw['data_gb'] = raw['data_gb'].astype('Int64')
        raw['profile_incomplete'] = raw[['data_gb','region','device_tier']].isna().any(axis=1)
        raw['region'] = raw['region'].fillna('Unknown')
        raw['device_tier'] = raw['device_tier'].fillna('Unknown')
        raw['is_postpaid'] = raw['plan_type'].isin(['postpaid_basic','postpaid_premium'])
        raw['excluded_from_pilot_plan'] = raw['plan_type'].isin(['family','business'])
        raw['unlimited_data'] = raw['data_gb'].eq(999).fillna(False).astype(bool)
    elif name == 'campaign_contacts':
        # Profiles are latest known values: do not claim these are historical.
        sample = set(x[0] for x in con.execute('SELECT sub_id FROM subscribers'))
        raw['subscriber_in_2026_sample'] = raw['sub_id'].isin(sample)
        raw['conversion_lag_days'] = (
            pd.to_datetime(raw['conversion_date'],errors='coerce') -
            pd.to_datetime(raw['contact_date'],errors='coerce')
        ).dt.days.astype('Int64')
    missing = set(TABLE_COLUMNS[name]) - set(raw.columns)
    extra = set(raw.columns) - set(TABLE_COLUMNS[name])
    if missing or extra:
        raise ValueError(f'Unexpected {name} columns. Missing={sorted(missing)}, extra={sorted(extra)}')
    return raw[TABLE_COLUMNS[name]]


def find_incoming_files(data_dir: Path) -> list[tuple[str, Path]]:
    """Discover new CSV batches placed under ./data/incoming/.

    A new support-notes batch can be named support_tickets_2026-11-07.csv,
    or support_tickets.csv. Files for all five tables are supported.
    This directory is not deleted or edited; reimports remain idempotent.
    """
    folder = data_dir / 'incoming'
    if not folder.exists():
        return []
    if not folder.is_dir():
        raise ValueError(f'Expected a directory: {folder}')
    found = []
    for path in sorted(folder.glob('*.csv')):
        candidates = [name for name in FILE_STEMS if re.fullmatch(
            re.escape(name) + r'(?:[\s_-].+|\(\d+\))?', path.stem, flags=re.I)]
        if len(candidates) != 1:
            raise ValueError(f'Cannot determine table for incoming file {path.name}. '
                             'Name the file support_tickets_YYYYMMDD.csv, '
                             'subscribers_YYYYMMDD.csv, campaigns_YYYYMMDD.csv, '
                             'campaign_copy_YYYYMMDD.csv or campaign_contacts_YYYYMMDD.csv.')
        found.append((candidates[0], path))
    return found


def _same(a, b):
    # SQLite stores integers as int; pandas conversion returns ints or None.
    return a == b


def append_table(con: sqlite3.Connection, name: str, frame: pd.DataFrame, source: str):
    """Subscriber profile UPSERT. Existing events stay immutable, with conflicts flagged."""
    columns = TABLE_COLUMNS[name]
    pk = PRIMARY_KEYS[name]
    info = {row[1] for row in con.execute(f'PRAGMA table_info("{name}")')}
    missing = set(columns) - info
    if missing:
        raise RuntimeError(f'Existing database {name} table missing columns: {sorted(missing)}')

    ignore_compare = {
        'support_tickets': {'note_review_status'},
        'campaign_contacts': {'subscriber_in_2026_sample','conversion_lag_days'},
    }.get(name,set())
    indexes = [(i, c) for i,c in enumerate(columns) if c not in ignore_compare]
    old_rows = dict((r[0],r) for r in con.execute(
        f'SELECT ' + ','.join('"'+c+'"' for c in columns) + f' FROM "{name}"'))
    inserts, updates, conflicts = [], [], []
    unchanged = 0
    seen_in_batch = {}
    for row in db_rows(frame):
        key = row[columns.index(pk)]
        if key in seen_in_batch:
            if seen_in_batch[key] == row:
                unchanged += 1
                continue
            raise ValueError(f'{name}: conflicting duplicate {pk} within this import: {key}')
        seen_in_batch[key] = row
        if key not in old_rows:
            inserts.append(row)
            continue
        prev = old_rows[key]
        mismatched = [c for i,c in indexes if not _same(row[i],prev[i])]
        if not mismatched:
            unchanged += 1
        elif name == 'subscribers':
            # Latest complete subscriber snapshot is authoritative. Do not update
            # historical events (tickets, contacts) or reviewed note labels.
            updates.append(row)
        else:
            conflicts.append({'timestamp_utc':datetime.now(timezone.utc).isoformat(timespec='seconds'),
                              'source':source, 'table':name,'primary_key':key,
                              'different_columns':','.join(mismatched),
                              'action':'SKIPPED existing event row preserved'})
    if inserts:
        if name in ('subscribers','support_tickets','campaign_contacts'):
            con.executemany('INSERT OR IGNORE INTO customer_ids(sub_id) VALUES (?)',
                            ((r[columns.index('sub_id')],) for r in inserts))
        statement = (f'INSERT INTO "{name}" (' + ','.join(f'"{c}"' for c in columns) +
                     ') VALUES (' + ','.join('?' for _ in columns) + ')')
        con.executemany(statement, inserts)
    if updates:
        assignments = ', '.join(f'"{c}"=?' for c in columns if c != pk)
        statement = f'UPDATE "{name}" SET {assignments} WHERE "{pk}"=?'
        con.executemany(statement, [tuple(r[i] for i,c in enumerate(columns) if c != pk)
                                    + (r[columns.index(pk)],) for r in updates])
    return {'new':len(inserts),'updated':len(updates),
            'unchanged':unchanged,'conflicts':len(conflicts)}, conflicts


def append_audit_csv(path: Path, records: list[dict]):
    """Append log rows while safely migrating logs created by the old version."""
    if not records:
        return
    new_rows = pd.DataFrame(records)
    if not path.exists():
        new_rows.to_csv(path,index=False)
        return
    old_cols = pd.read_csv(path,nrows=0).columns.tolist()
    if list(new_rows.columns) == old_cols:
        new_rows.to_csv(path,mode='a',header=False,index=False)
        return
    past = pd.read_csv(path)
    output = pd.concat([past,new_rows],ignore_index=True)
    tmp_path = path.with_name(path.name + '.writing')
    output.to_csv(tmp_path,index=False)
    os.replace(tmp_path,path)


TRACKING_SQL = """
CREATE TABLE IF NOT EXISTS ingested_sources (
    source_path TEXT PRIMARY KEY,
    table_name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    imported_at_utc TEXT NOT NULL
);
"""


def ensure_ingestion_tracking(con: sqlite3.Connection, data_dir: Path) -> None:
    """Migrate old DBs conservatively: treat unchanged original CSVs as baseline.

    For a legacy DB without the tracking table, initial original files are
    registered as already imported; new incoming files still import normally.
    This prevents original July-2026 snapshots from undoing fresher updates.
    """
    existed = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ingested_sources'").fetchone()
    con.execute(TRACKING_SQL)
    if not existed and data_dir.is_dir():
        for name in FILE_STEMS:
            try:
                path = locate_raw(data_dir,name).resolve()
            except FileNotFoundError:
                continue
            con.execute("""INSERT OR IGNORE INTO ingested_sources
                (source_path, table_name, sha256, imported_at_utc)
                VALUES (?, ?, ?, ?)""",
                (str(path), name, hash_file(path), datetime.now(timezone.utc).isoformat(timespec='seconds')))


def register_ingested_source(con: sqlite3.Connection, name: str, path: Path, file_hash: str) -> None:
    con.execute("""INSERT INTO ingested_sources (source_path, table_name, sha256, imported_at_utc)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(source_path) DO UPDATE SET
                     table_name=excluded.table_name,
                     sha256=excluded.sha256,
                     imported_at_utc=excluded.imported_at_utc""",
                (str(path.resolve()), name, file_hash,
                 datetime.now(timezone.utc).isoformat(timespec='seconds')))


def refresh_snapshots(con: sqlite3.Connection, out_dir: Path):
    # The _clean.csv files are export snapshots, not the source of truth.
    for name in FILE_STEMS:
        pd.read_sql_query(f'SELECT * FROM "{name}"', con).to_csv(
            out_dir / f'{name}_clean.csv',index=False,na_rep='',encoding='utf-8')
    pd.read_sql_query('SELECT * FROM support_note_labels', con).to_csv(
        out_dir / 'support_note_labels.csv', index=False, na_rep='', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(
        description='Formosa SQLite: initialize once; append events, UPSERT subscriber snapshots')
    parser.add_argument('--data-dir',type=Path,default=Path('data'))
    legacy = Path('outputs')
    output = legacy if (legacy / 'formosa_telecom.db').is_file() else Path(__file__).resolve().parents[1] / 'Output' / 'clean_to_sql'
    parser.add_argument('--out-dir',type=Path,default=output)
    parser.add_argument('--new-notes',type=Path,default=None,
                        help='Import new support tickets; existing tickets and reviewed labels remain untouched')
    parser.add_argument('--import-file',type=Path,default=None,
                        help='Import one incoming CSV of the type given by --table')
    parser.add_argument('--table',choices=FILE_STEMS,default=None)
    parser.add_argument('--no-snapshots',action='store_true',
                        help='Do not refresh clean CSV exports; database imports still occur')
    args = parser.parse_args()
    if args.new_notes and args.import_file:
        parser.error('Use only one of --new-notes and --import-file')
    if args.import_file and not args.table:
        parser.error('--table is required with --import-file')
    if args.table and not args.import_file:
        parser.error('--table requires --import-file')
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True,exist_ok=True)
    db_path = out_dir / 'formosa_telecom.db'
    input_file = args.new_notes or args.import_file
    single_table = 'support_tickets' if args.new_notes else args.table
    if input_file:
        input_file = input_file.resolve()
        if not input_file.is_file(): parser.error(f'No such input CSV: {input_file}')
    just_initialized = not db_path.exists()
    if just_initialized:
        if input_file:
            parser.error(f'Database not initialized: {db_path}. Run initial import with --data-dir first.')
        data_dir = args.data_dir.resolve()
        if data_dir == out_dir: parser.error('Data and output directories must differ')
        if not data_dir.is_dir(): parser.error(f'Missing data folder {data_dir}')
        sources = {name:locate_raw(data_dir,name) for name in FILE_STEMS}
        hashes = {name:hash_file(path) for name,path in sources.items()}
        tables, audit = clean_all(data_dir, new_notes=None)
        if hashes != {name:hash_file(path) for name,path in sources.items()}:
            raise RuntimeError('Raw input file changed while reading it; initialization aborted.')
        # Bootstrap only. build_database is NEVER called for an existing DB.
        build_database(tables,db_path)
        with closing(sqlite3.connect(db_path)) as con:
            con.execute('PRAGMA foreign_keys=ON')
            new_labels = ensure_support_labels(con)
            ensure_ingestion_tracking(con,data_dir)
            con.commit()
            if not args.no_snapshots: refresh_snapshots(con,out_dir)
        pd.DataFrame(audit).to_csv(out_dir/'cleaning_audit.csv',index=False)
        (out_dir/'schema.sql').write_text(SCHEMA_SQL + '\n' + SUPPORT_LABEL_SCHEMA + '\n' + TRACKING_SQL,encoding='utf-8')
        print(f'INIT: created database once at {db_path}; added {new_labels:,} provisional note labels')
        # Initial files are already ingested. Apply any optional incoming batches
        # immediately afterward (without rereading every canonical CSV).
        if not find_incoming_files(data_dir):
            return

    # Crucially, an EXISTING database is only ever opened; no temp database,
    # no DROP TABLE, no DELETE, no REPLACE and no rebuilding.
    sources_to_import = []
    if input_file:
        sources_to_import = [(single_table, input_file)]
    else:
        data_dir = args.data_dir.resolve()
        if not data_dir.is_dir(): parser.error(f'Missing data folder {data_dir}')
        sources_to_import = ([] if just_initialized else
                             [(name,locate_raw(data_dir,name)) for name in FILE_STEMS])
        sources_to_import.extend(find_incoming_files(data_dir))
    hashes = {str(path):hash_file(path) for _,path in sources_to_import}
    with closing(sqlite3.connect(db_path,timeout=30)) as con:
        con.execute('PRAGMA foreign_keys=ON')
        # Validate database before making changes.
        check = con.execute('PRAGMA integrity_check').fetchone()[0]
        if check!='ok': raise RuntimeError(f'Existing database failed integrity check: {check}')
        ensure_support_labels(con)  # Seed missing labels; preserves existing manual edits.
        ensure_ingestion_tracking(con, args.data_dir.resolve())
        con.commit()
        # Only import NEW/CHANGED sources. Otherwise the original July snapshot
        # could revert a newer subscriber profile from an incoming batch.
        known = dict(con.execute('SELECT source_path, sha256 FROM ingested_sources'))
        todo = [(name,path) for name,path in sources_to_import
                if input_file or known.get(str(path.resolve())) != hashes[str(path)]]
        # Table dependencies first; within a table, import canonical source first,
        # then timestamp-named incoming batches in ascending order.
        ordered = sorted(todo,key=lambda pair:(FILE_STEMS.index(pair[0]),
                 0 if pair[1].parent == args.data_dir.resolve() else 1,
                 pair[1].name))
        incoming = [(name,path,clean_import_file(name,path,con)) for name,path in ordered]
        if hashes != {str(path):hash_file(path) for _,path in sources_to_import}:
            raise RuntimeError('Input file changed while reading it; import aborted.')
        audit_rows, conflicts = [], []
        try:
            con.execute('BEGIN IMMEDIATE')
            for name,path,frame in incoming:
                tally, issues = append_table(con,name,frame,str(path))
                conflicts.extend(issues)
                audit_rows.append({
                    'timestamp_utc':datetime.now(timezone.utc).isoformat(timespec='seconds'),
                    'source':str(path),'table':name,'input_after_dedup':len(frame),
                    'inserted_new':tally['new'],'updated_existing':tally['updated'],
                    'skipped_identical':tally['unchanged'],
                    'skipped_conflicting':tally['conflicts'],
                })
                register_ingested_source(con,name,path,hashes[str(path)])
            new_labels = ensure_support_labels(con, setup_schema=False)
            fk_errors = con.execute('PRAGMA foreign_key_check').fetchall()
            if fk_errors: raise RuntimeError(f'Foreign key errors: {fk_errors[:5]}')
            con.commit()
        except Exception:
            con.rollback()
            raise
        # CSV logs and exports are written only after the DB transaction succeeds.
        append_audit_csv(out_dir/'ingestion_audit.csv',audit_rows)
        append_audit_csv(out_dir/'ingestion_conflicts.csv',conflicts)
        if not args.no_snapshots: refresh_snapshots(con,out_dir)
        print(f'INCREMENTAL: database reused at {db_path}; new labels={new_labels:,}; unchanged files skipped={len(sources_to_import)-len(incoming)}')
        for item in audit_rows:
            print(f'  {item["table"]:<20} +{item["inserted_new"]:,} new, '
                  f'{item["updated_existing"]:,} profiles updated, '	f'{item["skipped_identical"]:,} duplicates, '
                  f'{item["skipped_conflicting"]:,} changed-ID conflicts')
        if conflicts:
            print(f'  Check {out_dir / "ingestion_conflicts.csv"}; existing values preserved.')
        print('Subscriber profiles are updated from new snapshots; historical events and reviewed note labels are preserved.')


if __name__ == '__main__':
    main()
