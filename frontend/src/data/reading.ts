export const options = [
  {
    title: "Care before an offer",
    type: "Proposed retention pilot",
    description:
      "Use dated support signals to identify a relevant response. Review unresolved complaints before any promotion.",
    why: "A discount cannot fix a billing error or weak coverage.",
    test: "Compare one defined intervention with a randomly held-back group. Add a contact-only arm only if sample size and budget support it.",
    risk: "We have no measured targeted-retention save rate. High risk does not prove a customer will respond.",
  },
  {
    title: "A better fit for existing customers",
    type: "Upsell option",
    description:
      "Match approved upgrades or add-ons to eligible customers with a relevant need.",
    why: "More conversions can still mean less profit if an offer is expensive or purchases would happen anyway.",
    test: "Use within-campaign randomized comparisons, then validate eligibility and the policy on later data.",
    risk: "Past audiences were not randomized between offers. We cannot claim to know each customer's best offer.",
  },
  {
    title: "Acquisition that pays back",
    type: "Acquisition option",
    description:
      "Use attributed channel economics to choose where a prospective regional test is worth running.",
    why: "The channel receiving credit may not have caused the new line.",
    test: "Plan a regional comparison within the FAQ's limits and count the business cost of the test.",
    risk: "Historical paid campaigns have no individual holdout. Their revenue is attributed, not measured incremental value.",
  },
];

export const thinkingQuestions = [
  [
    "What do we actually know?",
    "Separate a client fact, an observed result, an assumption and an external benchmark.",
  ],
  [
    "Would it happen anyway?",
    "Ask what the comparison group would do without our campaign. Acceptance alone is not an incremental save.",
  ],
  [
    "Who does this leave out?",
    "Check eligibility, consent, customer value, complaints and people who never contact support.",
  ],
  [
    "Was it known at the time?",
    "Use information available before the decision. Latest plan and bill values may reflect later changes.",
  ],
  [
    "What would change our mind?",
    "Name the break-even effect, uncertainty, harm signal and decision date before launching.",
  ],
  [
    "Can somebody act on it?",
    "Show the owner, next action, cost and review step. An interesting chart is not a finished workflow.",
  ],
];

export const readingSources = [
  {
    title: "Risk is not response",
    author: "Eva Ascarza · Journal of Marketing Research, 2018",
    note: "High-risk customers are not necessarily the best retention targets.",
    url: "https://journals.sagepub.com/doi/10.1509/jmr.16.0163",
  },
  {
    title: "Helpful contact can backfire",
    author: "Ascarza, Iyengar & Schleicher · 2016",
    note: "A field experiment shows why churn must be measured across everyone assigned, including non-acceptors.",
    url: "https://journals.sagepub.com/doi/10.1509/jmr.13.0483",
  },
  {
    title: "Attribution is not causation",
    author: "Gordon and colleagues · Marketing Science, 2019",
    note: "Observational advertising estimates can disagree with randomized experimental effects.",
    url: "https://www.kellogg.northwestern.edu/academics-research/research/detail/2019/a-comparison-of-approaches-to-advertising-measurement-evidence-from/",
  },
  {
    title: "Show the product's value quickly",
    author: "YC · Garry Tan & Aaron Epstein design review",
    note: "Make the product understandable and get quickly to a concrete demonstration.",
    url: "https://www.ycombinator.com/blog/design-review-watch-aaron-and-garry",
  },
  {
    title: "Data to a business recommendation",
    author: "Adobe Analytics Challenge · historical precedent",
    note: "A comparable short marketing-analytics case format. The site says it did not run in 2025.",
    url: "https://adobeanalyticschallenge.com/",
  },
];

export function readingMarkdown() {
  return `# Team Vibbetech: the decision reading sheet\n\nPrepared 3 November 2026. A five-minute guide. These are proposals, not measured results or approved client decisions.\n\n## The idea\n\nHelp a marketer turn a customer signal into an eligible action, a reviewed message, a cost and a credible test of incremental profit. Care, human review and no offer are valid outcomes.\n\n## Options to discuss\n\n${options.map((o) => `### ${o.title}\n\n${o.description}\n\nWhy: ${o.why}\n\nHow to test: ${o.test}\n\nWhat could go wrong: ${o.risk}`).join("\n\n")}\n\n## Think critically\n\n${thinkingQuestions.map(([q, a]) => `### ${q}\n\n${a}`).join("\n\n")}\n\n## Discuss as a team\n\nChoose one pilot hypothesis. Write down the strongest reason it could fail, the simplest comparison that would test it, and the smallest worthwhile effect. Assign an owner for the next piece of evidence. Do not treat an attractive prototype as evidence that the intervention works.\n\n## Build order\n\n1. Finish the data map, cleaning log and time definitions.\n2. Validate support-note interpretation and compare a simple targeting baseline.\n3. Complete one brief-to-audience-to-message-to-export workflow.\n4. Choose the pilot using economics, uncertainty and operational capacity.\n5. Rehearse a concise demonstration and a recommendation the client can review.\n\n## References I used\n\n${readingSources
    .map((s) => `- [${s.title}](${s.url}) — ${s.author}. ${s.note}`)
    .join("\n")
    .replaceAll(" — ", ": ")}\n`;
}
