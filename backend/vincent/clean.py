#!/usr/bin/env python3
"""Formosa Telecom: repeatable, offline raw CSV -> cleaned CSV + relational SQLite.

Adapted for this submission from the author's standalone cleaning script. The
logic, the audit-log approach and the SQLite schema are preserved; what changed
is that `clean_all()` is now importable so `run_all.py` can call it as stage 1
instead of shelling out, and the defaults point at this repo's folders.

The data is messy on purpose, and every class of mess is handled explicitly:

* leading/trailing whitespace in `plan_type`, `category` and every other column
  (trimmed; the count of affected *cells* is logged, not rows)
* dates in ISO, `DD/MM/YYYY` and Chinese `YYYY年M月D日` form (all normalised to
  ISO text; an unparseable non-empty date is a hard error, never silently NaT)
* exact duplicate rows (dropped, keeping the first; counted in the audit)
* referential integrity (`campaign_contacts` may reference historical sub_ids
  that are not in the 2026 subscriber sample, so ALL observed ids are
  registered in a `customer_ids` table and the real foreign keys point there --
  no contact row is ever thrown away)

Raw inputs are never edited. Their sha256 is taken before and after the run and
compared, so a bug that writes into the source data is caught immediately.

Usage (standalone):
    python -m src.clean --data-dir "<raw>" --out-dir 4_outputs
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sqlite3
from contextlib import closing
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

POSTPAID_PLANS = ('postpaid_basic', 'postpaid_premium')
EXCLUDED_PLANS = ('family', 'business')


def locate_raw(folder: Path, stem: str) -> Path:
    exact = folder / f'{stem}.csv'
    if exact.is_file():
        return exact
    choices = [p for p in folder.glob(f'{stem}*.csv')
               if re.fullmatch(re.escape(stem) + r'\(\d+\)\.csv', p.name)]
    if not choices:
        raise FileNotFoundError(f'Missing input: {stem}.csv (or {stem}(N).csv) in {folder}')
    return max(choices, key=lambda p: int(re.search(r'\((\d+)\)\.csv$', p.name).group(1)))


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def parse_dates(series: pd.Series) -> pd.Series:
    """Parse ISO, DD/MM/YYYY and Chinese YYYY年M月D日 dates into datetimes.

    The Chinese form becomes `YYYY-M-D`, which `format='%Y-%m-%d'` accepts
    without zero padding. Anything that does not match either shape comes back
    NaT, and the caller treats a NaT from a non-empty input as a hard error.
    """
    normalized = (series.str.replace('年', '-', regex=False)
                        .str.replace('月', '-', regex=False)
                        .str.replace('日', '', regex=False))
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
    data_dir = Path(data_dir)
    tables = {}
    audit = []
    for name in FILE_STEMS:
        tables[name], original_count = clean_base(name, locate_raw(data_dir, name))
        audit.append({'dataset': name, 'check': 'row_count', 'before': original_count,
                      'after': len(tables[name]), 'affected': original_count - len(tables[name]),
                      'handling': 'Exact duplicate rows removed'})

    # Optional new support notes with exactly the same input columns.
    # No AI call happens here: note_review_status stays 'unprocessed' until the
    # AI step resolves it from the saved cache, or 'unknown' if it cannot.
    if new_notes is not None:
        new_frame, new_raw_count = clean_base('support_tickets', Path(new_notes))
        existing = tables['support_tickets']
        if list(existing.columns) != list(new_frame.columns):
            raise ValueError('New support-notes columns differ from support_tickets.csv')
        combined = pd.concat([existing, new_frame], ignore_index=True).drop_duplicates()
        if combined['ticket_id'].isna().any() or combined['ticket_id'].duplicated().any():
            raise ValueError('New notes contain conflicting ticket_ids; manual reconciliation required')
        added = len(combined) - len(existing)
        tables['support_tickets'] = combined.reset_index(drop=True)
        audit.append({'dataset': 'support_tickets', 'check': 'new_notes_ingested',
                      'before': len(existing), 'after': len(combined), 'affected': added,
                      'handling': f'Accepted {added} unique new records from {new_raw_count} input rows'})

    s = tables['subscribers']
    s['data_gb'] = s['data_gb'].astype('Int64')
    s['profile_incomplete'] = s[['data_gb', 'region', 'device_tier']].isna().any(axis=1)
    s['region'] = s['region'].fillna('Unknown')
    s['device_tier'] = s['device_tier'].fillna('Unknown')
    s['is_postpaid'] = s['plan_type'].isin(list(POSTPAID_PLANS))
    s['excluded_from_pilot_plan'] = s['plan_type'].isin(list(EXCLUDED_PLANS))
    s['unlimited_data'] = s['data_gb'].eq(999).fillna(False).astype(bool)

    t = tables['support_tickets']
    # Note is not AI-classified yet; new notes can be unprocessed or unknown.
    t['note_review_status'] = t['free_text_note'].notna().map({True: 'unprocessed', False: 'unknown'})

    c = tables['campaigns']
    cost_cols = ['media_twd', 'messaging_twd', 'offer_twd', 'creative_twd']
    cost_diff = c['spend_twd'] - c[cost_cols].fillna(0).sum(axis=1)
    bad_cost = int(cost_diff.ne(0).fillna(True).sum())
    audit.append({'dataset': 'campaigns', 'check': 'spend_total_mismatches', 'before': len(c),
                  'after': len(c), 'affected': bad_cost, 'handling': 'Checked, no spend values overwritten'})
    type_ok = ((c['channel_type'].eq('owned') & c['channel'].isin(OWNED_CHANNELS)) |
               (c['channel_type'].eq('paid') & c['channel'].isin(PAID_CHANNELS)))
    audit.append({'dataset': 'campaigns', 'check': 'invalid_channel_types', 'before': len(c),
                  'after': len(c), 'affected': int((~type_ok).sum()),
                  'handling': 'Checked, no channel values overwritten'})

    p = tables['campaign_copy']
    footer_full = p['body'].fillna('').str.contains(FULL_LEGAL, regex=False)
    footer_short = p['body'].fillna('').str.contains(SHORT_LEGAL, regex=False)
    audit.append({'dataset': 'campaign_copy', 'check': 'body_missing_exact_full_footer',
                  'before': len(p), 'after': len(p), 'affected': int((~footer_full).sum()),
                  'handling': 'For review only: SMS/LINE may use a short footer; check actual final message'})
    audit.append({'dataset': 'campaign_copy', 'check': 'body_missing_both_footer_variants',
                  'before': len(p), 'after': len(p), 'affected': int((~(footer_full | footer_short)).sum()),
                  'handling': 'For review only; copy body alone is not always the full customer-facing piece'})

    r = tables['campaign_contacts']
    r['subscriber_in_2026_sample'] = r['sub_id'].isin(set(s['sub_id'].dropna()))
    camp_lookup = c.set_index('campaign_id')
    exists = r['campaign_id'].isin(set(c['campaign_id'].dropna()))
    audit.append({'dataset': 'campaign_contacts', 'check': 'invalid_campaign_ids', 'before': len(r),
                  'after': len(r), 'affected': int((~exists).sum()),
                  'handling': 'Foreign key enforced in SQL; invalid IDs fail import'})
    expected_channel = r['campaign_id'].map(camp_lookup['channel'])
    audit.append({'dataset': 'campaign_contacts', 'check': 'campaign_channel_mismatches',
                  'before': len(r), 'after': len(r),
                  'affected': int((r['channel'] != expected_channel).fillna(False).sum()),
                  'handling': 'Audit only; no redundant flag column'})
    expected_month = r['campaign_id'].map(camp_lookup['month'])
    month_mismatch = (r['contact_date'].str[:7] != expected_month).fillna(False)
    audit.append({'dataset': 'campaign_contacts', 'check': 'campaign_month_mismatches',
                  'before': len(r), 'after': len(r), 'affected': int(month_mismatch.sum()),
                  'handling': 'Retain source date; audit only'})
    audit.append({'dataset': 'campaign_contacts', 'check': 'historical_contacts_without_2026_profile',
                  'before': len(r), 'after': len(r), 'affected': int((~r['subscriber_in_2026_sample']).sum()),
                  'handling': 'Retain contact and source sub_id; join via customer_ids registry'})
    r['conversion_lag_days'] = (
        pd.to_datetime(r['conversion_date'], errors='coerce')
        - pd.to_datetime(r['contact_date'], errors='coerce')
    ).dt.days.astype('Int64')

    # 'opened' on SMS/calls/paid/holdout is intentionally missing (not zero).
    measurable = r['group'].eq('treatment') & r['channel'].isin(['Email', 'LINE', 'App Push'])
    unexpected_missing_opened = int((measurable & r['opened'].isna()).sum())
    audit.append({'dataset': 'campaign_contacts', 'check': 'missing_opened_on_measurable_treatment',
                  'before': len(r), 'after': len(r), 'affected': unexpected_missing_opened,
                  'handling': 'Review if nonzero; no missing opened value is forced to zero'})
    audit.append({'dataset': 'campaign_contacts', 'check': 'structurally_unavailable_opened',
                  'before': len(r), 'after': len(r),
                  'affected': int((~measurable & r['opened'].isna()).sum()),
                  'handling': 'Keep as SQL NULL (not applicable), never impute 0'})

    # Before/after value-level audit. These counts measure CELLS, not rows.
    # In particular, a reduction in missing numeric cells can come from deduplication,
    # and missing categorical cells are represented by 'Unknown' (not inferred values).
    for name in FILE_STEMS:
        original = pd.read_csv(locate_raw(data_dir, name), dtype='string',
                               keep_default_na=False, encoding='utf-8-sig')
        cleaned = tables[name]
        common = [col for col in original.columns if col in cleaned.columns]
        whitespace_before = sum(int((original[col] != original[col].str.strip()).sum())
                                for col in common)
        whitespace_after = sum(int((cleaned[col].astype('string').notna() &
                                    cleaned[col].astype('string').ne(
                                        cleaned[col].astype('string').str.strip())).fillna(False).sum())
                               for col in common)
        audit.append({'dataset': name, 'check': 'leading_trailing_whitespace_cells',
                      'before': whitespace_before, 'after': whitespace_after,
                      'affected': whitespace_before - whitespace_after,
                      'handling': 'Trimmed leading/trailing whitespace; count is cells, not rows'})
        for date_field in DATE_FIELDS[name]:
            raw_token = original[date_field].str.strip()
            raw_non_iso = raw_token.ne('') & ~raw_token.str.fullmatch(r'\d{4}-\d{2}-\d{2}', na=False)
            clean_token = cleaned[date_field].astype('string')
            clean_non_iso = clean_token.notna() & ~clean_token.str.fullmatch(
                r'\d{4}-\d{2}-\d{2}', na=False)
            audit.append({'dataset': name, 'check': f'non_iso_dates:{date_field}',
                          'before': int(raw_non_iso.sum()), 'after': int(clean_non_iso.sum()),
                          'affected': int(raw_non_iso.sum()) - int(clean_non_iso.sum()),
                          'handling': 'Date standardization; includes raw duplicate rows in before count'})
        monitored = {
            'subscribers': ['data_gb', 'region', 'device_tier'],
            'support_tickets': ['date', 'category', 'free_text_note'],
        }.get(name, [])
        for field in monitored:
            raw_missing = int(original[field].str.strip().eq('').sum())
            clean_missing = int(cleaned[field].isna().sum())
            explanation = ('Missing categorical values labeled Unknown' if field in ('region', 'device_tier')
                           else 'Missing preserved; count may fall after deduplication')
            audit.append({'dataset': name, 'check': f'missing_values:{field}',
                          'before': raw_missing, 'after': clean_missing,
                          'affected': raw_missing - clean_missing, 'handling': explanation})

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
            int(v) if type(v).__name__.startswith(('int', 'uint')) else v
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
    path = Path(path)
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


def run_clean(data_dir: Path, out_dir: Path, new_notes: Path | None = None) -> dict:
    """Stage 1 of the pipeline: clean, audit, persist. Importable by run_all.py.

    Returns a dict with the cleaned tables, the audit rows, the SQL row counts
    and the verified input hashes, so the caller can log and manifest them.
    """
    data_dir, out_dir = Path(data_dir).resolve(), Path(out_dir).resolve()
    if not data_dir.is_dir():
        raise NotADirectoryError(f'Data folder does not exist: {data_dir}')
    if data_dir == out_dir:
        raise ValueError('Data and output folders must be different')

    sources = {name: locate_raw(data_dir, name) for name in FILE_STEMS}
    before_hashes = {name: hash_file(path) for name, path in sources.items()}
    if new_notes is not None:
        new_notes = Path(new_notes).resolve()
        if not new_notes.is_file():
            raise FileNotFoundError(f'New support-notes file does not exist: {new_notes}')
        before_hashes['new_notes'] = hash_file(new_notes)

    tables, audit = clean_all(data_dir, new_notes=new_notes)
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = build_database(tables, out_dir / 'formosa_telecom.db')
    for name in FILE_STEMS:
        tables[name].to_csv(out_dir / f'{name}_clean.csv', index=False, na_rep='', encoding='utf-8')
    pd.DataFrame(audit).to_csv(out_dir / 'cleaning_audit.csv', index=False)
    (out_dir / 'schema.sql').write_text(SCHEMA_SQL, encoding='utf-8')

    after_hashes = {name: hash_file(path) for name, path in sources.items()}
    if new_notes is not None:
        after_hashes['new_notes'] = hash_file(new_notes)
    if before_hashes != after_hashes:
        raise RuntimeError('Raw file hashes changed unexpectedly!')

    return {'tables': tables, 'audit': audit, 'counts': counts, 'input_hashes': before_hashes}


def main():
    parser = argparse.ArgumentParser(
        description='Build Formosa cleaned CSVs + relational SQLite database offline')
    parser.add_argument('--data-dir', type=Path, default=Path('data'))
    parser.add_argument('--out-dir', type=Path, default=Path('4_outputs'))
    parser.add_argument('--new-notes', type=Path, default=None,
                        help='Optional additional support-notes CSV, same raw columns as support_tickets.csv')
    args = parser.parse_args()
    result = run_clean(args.data_dir, args.out_dir, args.new_notes)
    print('Formosa database built successfully')
    for name, num in result['counts'].items():
        print(f'  {name:<20} {num:>8,} rows')
    print('Database:', Path(args.out_dir).resolve() / 'formosa_telecom.db')
    print('Outputs: 5 cleaned CSVs + schema.sql + cleaning_audit.csv')
    print('Original input hashes verified unchanged.')


if __name__ == '__main__':
    main()
