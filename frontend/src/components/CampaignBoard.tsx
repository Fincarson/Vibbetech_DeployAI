import { useId, useState } from "react";
import { ArrowUpRight, ChevronDown } from "lucide-react";
import type { Campaign } from "../data/contracts";
import { goalNames, money } from "../lib/analysis";
import {
  campaignEvidenceNote,
  campaignLane,
  performanceLanes,
} from "../lib/campaignPerformance";

const initialCards = 3;
const nextCards = 6;
const monthLabel = new Intl.DateTimeFormat("en", {
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

function CampaignCard({
  campaign,
  onOpen,
}: {
  campaign: Campaign;
  onOpen: () => void;
}) {
  const title = useId();
  const context = useId();
  const suffix = campaign.month ? ` · ${campaign.month}` : "";
  const name =
    suffix && campaign.name.endsWith(suffix)
      ? campaign.name.slice(0, -suffix.length)
      : campaign.name;
  const isHoldout =
    campaign.evidence === "holdout" && campaign.incrementalMargin !== null;
  const isAttributed = campaign.evidence === "attributed";
  return (
    <button
      className="campaign-board-card"
      aria-labelledby={title}
      aria-describedby={context}
      onClick={onOpen}
    >
      <strong id={title}>{name}</strong>
      <span className="campaign-card-top">
        <span>
          {goalNames[campaign.goal]} · {campaign.channel}
        </span>
        <ArrowUpRight size={15} aria-hidden="true" />
      </span>
      <span id={context} className="campaign-card-context">
        <span className="campaign-card-metric">
          {isHoldout
            ? "Result after costs"
            : isAttributed
              ? "Sales credit (not tested)"
              : campaign.proposal ? "Budget reserved" : "Result"}
          <b className="sensitive">
            {isHoldout
              ? money(campaign.incrementalMargin, true)
              : isAttributed
                ? money(campaign.creditedMargin, true)
                : campaign.proposal ? money(campaign.proposal.reserved, true) : "Not run yet"}
          </b>
        </span>
        <span className="campaign-card-foot">
          <span>{campaignEvidenceNote(campaign)}</span>
          {campaign.month && (
            <time dateTime={campaign.month}>
              {monthLabel.format(new Date(campaign.month + "-01"))}
            </time>
          )}
        </span>
      </span>
    </button>
  );
}

function CampaignLane({
  lane,
  campaigns,
  onSelect,
  mobileActive,
}: {
  lane: (typeof performanceLanes)[number];
  campaigns: Campaign[];
  onSelect: (campaign: Campaign) => void;
  mobileActive: boolean;
}) {
  const id = useId();
  const [limit, setLimit] = useState(initialCards);
  const remaining = campaigns.length - limit;
  return (
    <section
      className="campaign-board-lane"
      data-lane={lane.id}
      data-mobile-active={mobileActive}
      aria-labelledby={id}
    >
      <header>
        <h3 id={id}>
          <i aria-hidden="true" />
          {lane.label}
        </h3>
        <span className="campaign-lane-count">
          {campaigns.length} {campaigns.length === 1 ? "campaign" : "campaigns"}
        </span>
        <p>{lane.description}</p>
      </header>
      {campaigns.length > 0 ? (
        <ul>
          {campaigns.slice(0, limit).map((campaign) => (
            <li key={campaign.id}>
              <CampaignCard
                campaign={campaign}
                onOpen={() => onSelect(campaign)}
              />
            </li>
          ))}
        </ul>
      ) : (
        <p className="campaign-lane-empty">None for the current filters.</p>
      )}
      {(remaining > 0 || limit > initialCards) && (
        <div className="campaign-lane-more">
          {remaining > 0 && (
            <button
              className="text-button"
              onClick={() => setLimit(limit + nextCards)}
            >
              Show {Math.min(remaining, nextCards)} more{" "}
              <ChevronDown size={14} />
            </button>
          )}
          {limit > initialCards && (
            <button
              className="text-button"
              onClick={() => setLimit(initialCards)}
            >
              Show fewer
            </button>
          )}
        </div>
      )}
    </section>
  );
}

export default function CampaignBoard({
  campaigns,
  onSelect,
}: {
  campaigns: Campaign[];
  onSelect: (campaign: Campaign) => void;
}) {
  const [mobileLane, setMobileLane] = useState<ReturnType<
    typeof campaignLane
  > | null>(null);
  const groups = {
    positive: [] as Campaign[],
    negative: [] as Campaign[],
    unmeasured: [] as Campaign[],
  };
  for (const campaign of campaigns)
    groups[campaignLane(campaign)].push(campaign);
  groups.positive.sort(
    (a, b) => (b.incrementalMargin ?? 0) - (a.incrementalMargin ?? 0),
  );
  groups.negative.sort(
    (a, b) => (a.incrementalMargin ?? 0) - (b.incrementalMargin ?? 0),
  );
  groups.unmeasured.sort((a, b) => b.spend - a.spend);
  const activeLane =
    mobileLane ??
    performanceLanes.find((lane) => groups[lane.id].length > 0)?.id;
  const sparse = campaigns.filter((c) => c.holdout?.sparse).length;
  return (
    <section
      className="campaign-board"
      aria-labelledby="campaign-board-heading"
    >
      <div className="campaign-board-heading">
        <div>
          <h2 id="campaign-board-heading">Campaign results</h2>
          <p>
            {sparse > 0
              ? `${sparse} tested campaigns had few responses, so treat them as early signals.`
              : "Open a campaign to see its numbers and how sure we are."}
          </p>
        </div>
        <details className="campaign-board-rules">
          <summary>
            How campaigns are sorted <ChevronDown size={14} />
          </summary>
          <p>
            Each tested campaign is compared with similar customers who did not
            receive it. Above NT$0 after costs means it made money; below means
            it lost money. Drafts and campaigns that only have sales credit sit
            in Not tested yet. Open a campaign for group sizes and its likely
            range.
          </p>
        </details>
      </div>
      <div
        className="campaign-lane-picker"
        role="group"
        aria-label="Choose a performance lane"
      >
        {performanceLanes.map((lane) => (
          <button
            key={lane.id}
            aria-pressed={activeLane === lane.id}
            onClick={() => setMobileLane(lane.id)}
          >
            {lane.label}
            <strong>{groups[lane.id].length}</strong>
          </button>
        ))}
      </div>
      <div className="campaign-board-grid">
        {performanceLanes.map((lane) => (
          <CampaignLane
            key={lane.id}
            lane={lane}
            campaigns={groups[lane.id]}
            onSelect={onSelect}
            mobileActive={activeLane === lane.id}
          />
        ))}
      </div>
    </section>
  );
}
