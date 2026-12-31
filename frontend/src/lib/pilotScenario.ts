import type { PilotScenario, PilotSimulation } from "../data/pilot";

export type PilotSelection = Pick<
  PilotScenario,
  "design" | "baselineBp" | "uptakePct" | "liftBp"
>;

export const pilotStorageKey = "formosa-pilot-scenario";

/** The planner's default scenario, or the demo draft she saved there. */
export function initialSelection(bundle: PilotSimulation): PilotSelection {
  const defaults = {
    design:
      bundle.designs.find((design) => design.id === "balanced")?.id ??
      bundle.designs[0].id,
    baselineBp: bundle.baselines.includes(550) ? 550 : bundle.baselines[0],
    uptakePct: bundle.uptakes.includes(10) ? 10 : bundle.uptakes[0],
    liftBp: bundle.lifts.includes(100) ? 100 : bundle.lifts[0],
  };
  if (bundle.source === "demo") {
    try {
      const draft = JSON.parse(localStorage.getItem(pilotStorageKey) ?? "null");
      if (
        draft?.source === "demo" &&
        bundle.designs.some((design) => design.id === draft.design) &&
        bundle.baselines.includes(draft.baselineBp) &&
        bundle.uptakes.includes(draft.uptakePct) &&
        bundle.lifts.includes(draft.liftBp)
      )
        return draft;
    } catch {
      // The simulator also works in a browser that disables storage.
    }
  }
  return defaults;
}

export function findScenario(
  bundle: PilotSimulation,
  selection: PilotSelection,
): PilotScenario | undefined {
  return bundle.scenarios.find(
    (row) =>
      row.design === selection.design &&
      row.baselineBp === selection.baselineBp &&
      row.uptakePct === selection.uptakePct &&
      row.liftBp === selection.liftBp,
  );
}

/** "1.00 per 100": basis points as cancellations per 100 customers. */
export const per100 = (value: number | null) =>
  value === null
    ? "Outside modeled range"
    : `${(value / 100).toFixed(2)} per 100`;
