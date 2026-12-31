import type { AnalysisRepository, MonthlyChurn, WorkspaceSnapshot } from './contracts';

/** Entirely synthetic UI fixtures. No case data, customer notes or reference values. */
export const demoSnapshot: WorkspaceSnapshot = {
  schemaVersion: 1,
  mode: 'demo',
  provenance: {
    label: 'Illustrative data',
    description: 'Synthetic fixtures for interface development. Not measured Formosa results or model predictions.',
    generatedAt: '2026-07-01',
  },
  campaigns: [
    { id: 'DEMO-001', month: '2026-01', name: 'A better fit for basic', goal: 'upsell', channel: 'SMS', audience: 18400, spend: 248000, incrementalMargin: 184000, creditedMargin: 380000, lift: .008, evidence: 'holdout', status: 'Explore', note: 'Demonstrates a holdout comparison. Validate historical eligibility before using this type of segment.' },
    { id: 'DEMO-002', month: '2026-02', name: 'More room to connect', goal: 'retention', channel: 'LINE', audience: 6200, spend: 312000, incrementalMargin: 96000, creditedMargin: 276000, lift: .012, evidence: 'planned', status: 'Draft', note: 'A scenario only. Retention response must be learned from a randomized pilot.' },
    { id: 'DEMO-003', month: '2026-03', name: 'Welcome back, on your terms', goal: 'acquisition', channel: 'Email', audience: 12800, spend: 184000, incrementalMargin: 74000, creditedMargin: 296000, lift: .004, evidence: 'holdout', status: 'Review', note: 'Illustrates a former-customer campaign. Consent and the approved comeback offer need validation.' },
    { id: 'DEMO-004', month: '2026-04', name: 'Ready for the next journey', goal: 'upsell', channel: 'App push', audience: 24600, spend: 126000, incrementalMargin: -42000, creditedMargin: 136000, lift: -.001, evidence: 'holdout', status: 'Review', note: 'Demonstrates an unfavorable result. A campaign can receive credited revenue and still lose incremental margin.' },
    { id: 'DEMO-005', month: '2026-05', name: 'Find your next connection', goal: 'acquisition', channel: 'Google Search', audience: 38000, spend: 460000, incrementalMargin: null, creditedMargin: 498000, lift: null, evidence: 'attributed', status: 'Review', note: 'No individual holdout: attributed revenue must not be presented as incremental profit.' },
    { id: 'DEMO-006', month: '2026-06', name: 'A conversation before goodbye', goal: 'retention', channel: 'Outbound call', audience: 1800, spend: 208000, incrementalMargin: 112000, creditedMargin: 284000, lift: .018, evidence: 'planned', status: 'Draft', note: 'Illustrates a care-first pilot. Connected conversation capacity and complaint status require checks.' },
  ],
  trend: Array.from({ length: 26 }, (_, i) => ({
    date: new Date(Date.UTC(2026, 0, 1 + i * 7)).toISOString().slice(0, 10),
    attributed: Math.round((90 + i * 28 + Math.sin(i * .62) * 56) * 1000),
    incremental: Math.round((35 + i * 12 + Math.sin(i * .64) * 33) * 1000),
  })),
  segments: [
    { id: 'SEG-01', unit: 'customers', name: 'Recent cancellation signal', count: 1240, signal: 'Expressed an intention to leave', action: 'Review for a care-first response', state: 'Review' },
    { id: 'SEG-02', unit: 'customers', name: 'Basic customers asking for more', count: 3860, signal: 'A stated need for a larger allowance', action: 'Validate plan-upgrade eligibility', state: 'Eligible' },
    { id: 'SEG-03', unit: 'customers', name: 'Open billing concern', count: 428, signal: 'Complaint needs human resolution', action: 'Suppress promotion; route to care', state: 'Suppressed' },
    { id: 'SEG-04', unit: 'notes', name: 'New notes awaiting review', count: 86, signal: 'No saved AI interpretation', action: 'Keep unknown until reviewed', state: 'Review' },
  ],
};

// Separate monthly example cohort for exploring the churn chart.
let demoAtRisk = 11200;
export const demoChurn: MonthlyChurn[] = [174, 148, 176, 161, 183, 169].map(
  (left_sample, i) => {
    const postpaid_at_risk_sample = demoAtRisk;
    demoAtRisk -= left_sample;
    return {
      month: `2026-0${i + 1}`,
      left_sample,
      postpaid_at_risk_sample,
      rate: left_sample / postpaid_at_risk_sample,
    };
  },
);

export const demoRepository: AnalysisRepository = {
  async load(signal) {
    if (signal?.aborted) throw new DOMException('Request aborted', 'AbortError');
    return structuredClone(demoSnapshot);
  },
};
