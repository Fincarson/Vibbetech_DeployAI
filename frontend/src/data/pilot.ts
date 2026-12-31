export interface PilotDesign {
  id: string;
  label: string;
  treated: number;
  control: number;
}

export interface PilotScenario {
  design: string;
  baselineBp: number;
  uptakePct: number;
  liftBp: number;
  expectedCost: number;
  ceilingCost: number;
  expectedCredit: number;
  expectedNet: number;
  breakEvenBp: number | null;
  mdeBp: number | null;
  paybackMonth: number | null;
  savedAt90: number;
  monthlyMargin: number[];
  netP10: number;
  netP90: number;
  profitChance: number;
  detectionChance: number;
}

export interface PilotSimulation {
  version: 1;
  source: "case" | "demo";
  trials: number;
  seed: number;
  costs: {
    creativeTwd: number;
    smsTwd: number;
    billTwd: number;
    offerTwd: number;
    capTwd: number;
    eligibleSample: number | null;
    smsReachCeiling: number | null;
    creativeReferences: string[];
  };
  designs: PilotDesign[];
  baselines: number[];
  uptakes: number[];
  lifts: number[];
  scenarios: PilotScenario[];
}

export function isPilotSimulation(value: unknown): value is PilotSimulation {
  if (!value || typeof value !== "object") return false;
  const pilot = value as PilotSimulation;
  const cost = pilot.costs;
  const probability = (n: number) => Number.isFinite(n) && n >= 0 && n <= 1;
  const count = (n: number) => Number.isSafeInteger(n) && n > 0;
  const validOptions = (options: number[], min: number, max: number) =>
    Array.isArray(options) &&
    options.length > 0 &&
    new Set(options).size === options.length &&
    options.every((n) => Number.isSafeInteger(n) && n >= min && n <= max);
  if (
    pilot.version !== 1 ||
    !["case", "demo"].includes(pilot.source) ||
    !count(pilot.trials) ||
    !count(pilot.seed) ||
    !cost ||
    ![
      cost.creativeTwd,
      cost.smsTwd,
      cost.billTwd,
      cost.offerTwd,
      cost.capTwd,
    ].every((n) => Number.isFinite(n) && n >= 0) ||
    cost.capTwd === 0 ||
    (cost.eligibleSample !== null && !count(cost.eligibleSample)) ||
    (cost.smsReachCeiling !== null && !count(cost.smsReachCeiling)) ||
    !Array.isArray(cost.creativeReferences) ||
    !cost.creativeReferences.every((id) => typeof id === "string") ||
    !Array.isArray(pilot.designs) ||
    pilot.designs.length === 0 ||
    !validOptions(pilot.baselines, 1, 10_000) ||
    !validOptions(pilot.uptakes, 0, 100) ||
    !validOptions(pilot.lifts, -10_000, 10_000) ||
    !Array.isArray(pilot.scenarios)
  )
    return false;

  const designs = new Map<string, PilotDesign>();
  for (const design of pilot.designs) {
    if (
      !design ||
      typeof design.id !== "string" ||
      typeof design.label !== "string" ||
      !count(design.treated) ||
      !count(design.control) ||
      designs.has(design.id)
    )
      return false;
    designs.set(design.id, design);
  }
  const expected =
    designs.size *
    pilot.baselines.length *
    pilot.uptakes.length *
    pilot.lifts.length;
  if (pilot.scenarios.length !== expected) return false;
  const seen = new Set<string>();
  for (const scenario of pilot.scenarios) {
    if (
      !scenario ||
      !designs.has(scenario.design) ||
      !pilot.baselines.includes(scenario.baselineBp) ||
      !pilot.uptakes.includes(scenario.uptakePct) ||
      !pilot.lifts.includes(scenario.liftBp) ||
      ![
        scenario.expectedCost,
        scenario.ceilingCost,
        scenario.expectedCredit,
        scenario.expectedNet,
        scenario.netP10,
        scenario.netP90,
        scenario.savedAt90,
      ].every(Number.isFinite) ||
      scenario.expectedCost < 0 ||
      scenario.ceilingCost < scenario.expectedCost ||
      scenario.netP10 > scenario.netP90 ||
      !probability(scenario.profitChance) ||
      !probability(scenario.detectionChance) ||
      !Array.isArray(scenario.monthlyMargin) ||
      scenario.monthlyMargin.length !== 6 ||
      !scenario.monthlyMargin.every(Number.isFinite) ||
      ![scenario.breakEvenBp, scenario.mdeBp].every(
        (n) =>
          n === null ||
          (Number.isFinite(n) && n >= 0 && n <= scenario.baselineBp),
      ) ||
      (scenario.paybackMonth !== null &&
        (!count(scenario.paybackMonth) || scenario.paybackMonth > 6))
    )
      return false;
    const key = JSON.stringify([
      scenario.design,
      scenario.baselineBp,
      scenario.uptakePct,
      scenario.liftBp,
    ]);
    if (seen.has(key)) return false;
    seen.add(key);
  }
  return true;
}
