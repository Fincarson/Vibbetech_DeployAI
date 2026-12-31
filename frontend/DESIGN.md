---
name: Formosa
description: A dark analytics studio for the CMO, in Formosa forest and mint.
colors:
  forest: "#064d36"
  mint: "#d9ebe3"
  canvas: "#0f0f0f"
  panel: "#181818"
  elevated: "#212121"
  recessed: "#141414"
  control: "#272727"
  hover: "#313131"
  selected: "#1d3a2e"
  callout: "#1f2622"
  ink: "#f1f1f1"
  ink-secondary: "#c8c8c8"
  ink-muted: "#aaaaaa"
  on-accent: "#064d36"
  accent: "#d9ebe3"
  accent-hover: "#ffffff"
  line: "#303030"
  line-strong: "#4d4d4d"
  success: "#7fd1a8"
  success-surface: "#183528"
  danger: "#ff8a80"
  danger-surface: "#3a1f1d"
  warning: "#f2c66d"
  warning-surface: "#33290f"
  info: "#8ab4f8"
  info-surface: "#1c2a3d"
  series-purple: "#c5b3f0"
  graph-grid: "#2c2c2c"
  tile-retention: "#0b5c40"
  tile-upsell: "#284b78"
  tile-acquisition: "#6b4e12"
  tile-ink: "#ffffff"
  light-canvas: "#f9f9f9"
  light-panel: "#ffffff"
  light-recessed: "#f6f6f6"
  light-control: "#f2f2f2"
  light-hover: "#e5e5e5"
  light-callout: "#f1f6f3"
  light-ink: "#0f0f0f"
  light-ink-secondary: "#3d3d3d"
  light-ink-muted: "#606060"
  light-accent-hover: "#0a3a2a"
  light-line: "#e5e5e5"
  light-line-strong: "#c4c4c4"
  light-success: "#0b6646"
  light-success-surface: "#e2f1e9"
  light-danger: "#c5221f"
  light-danger-surface: "#fce8e6"
  light-warning: "#855d00"
  light-warning-surface: "#fef4dc"
  light-info: "#065fd4"
  light-info-surface: "#e8f0fe"
  light-series-purple: "#5b43a0"
  light-tile-upsell: "#2f5d97"
  light-tile-acquisition: "#8a6100"
typography:
  wordmark:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "22px"
    fontWeight: 700
    letterSpacing: "-0.04em"
  page-title:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "28px"
    fontWeight: 700
    lineHeight: 1.2
    letterSpacing: "-0.01em"
  kpi-value:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "30px"
    fontWeight: 500
    lineHeight: 1.1
    fontFeature: "tnum"
  headline:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "22px"
    fontWeight: 600
    letterSpacing: "-0.01em"
  section-title:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "20px"
    fontWeight: 600
  card-title:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "18px"
    fontWeight: 600
  item-title:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "15.5px"
    fontWeight: 500
    lineHeight: 1.4
  nav:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "15px"
    fontWeight: 400
  lede:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "14.5px"
    fontWeight: 400
    lineHeight: 1.5
  body:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "14px"
    fontWeight: 400
  control:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "14px"
    fontWeight: 500
  meta:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "12.5px"
    fontWeight: 500
  caption:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "12px"
    fontWeight: 400
  tab-label:
    fontFamily: "Roboto, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif"
    fontSize: "11px"
    fontWeight: 500
rounded:
  badge: "6px"
  control: "8px"
  tile: "10px"
  card: "12px"
  dialog: "14px"
  pill: "18px"
  circle: "50%"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  card-y: "20px"
  xl: "24px"
  2xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    typography: "{typography.control}"
    rounded: "{rounded.pill}"
    padding: "0 16px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-secondary:
    backgroundColor: "{colors.control}"
    textColor: "{colors.ink}"
    typography: "{typography.control}"
    rounded: "{rounded.pill}"
    padding: "0 16px"
    height: "36px"
  button-secondary-hover:
    backgroundColor: "{colors.hover}"
  button-text:
    textColor: "{colors.accent}"
    typography: "{typography.control}"
    padding: "4px 0"
  icon-button:
    textColor: "{colors.ink}"
    rounded: "{rounded.circle}"
    size: "40px"
  icon-button-hover:
    backgroundColor: "{colors.hover}"
  chip-filter:
    backgroundColor: "{colors.control}"
    textColor: "{colors.ink}"
    typography: "{typography.control}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "32px"
  chip-filter-hover:
    backgroundColor: "{colors.hover}"
  chip-filter-selected:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.canvas}"
  chip-question:
    backgroundColor: "{colors.control}"
    textColor: "{colors.ink}"
    typography: "{typography.control}"
    rounded: "{rounded.pill}"
    padding: "0 16px 0 12px"
    height: "36px"
  chip-question-selected:
    backgroundColor: "{colors.selected}"
    textColor: "{colors.accent}"
  badge:
    backgroundColor: "{colors.control}"
    textColor: "{colors.ink-secondary}"
    typography: "{typography.label}"
    rounded: "{rounded.badge}"
    padding: "0 9px"
    height: "24px"
  badge-tested:
    backgroundColor: "{colors.success-surface}"
    textColor: "{colors.success}"
  badge-credited:
    backgroundColor: "{colors.warning-surface}"
    textColor: "{colors.warning}"
  badge-danger:
    backgroundColor: "{colors.danger-surface}"
    textColor: "{colors.danger}"
  badge-info:
    backgroundColor: "{colors.info-surface}"
    textColor: "{colors.info}"
  card:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "20px 24px"
  callout:
    backgroundColor: "{colors.callout}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "16px 18px"
  kpi-tab:
    textColor: "{colors.ink}"
    typography: "{typography.kpi-value}"
    padding: "18px 12px 16px"
  kpi-tab-hover:
    backgroundColor: "{colors.hover}"
  kpi-tab-active:
    backgroundColor: "{colors.control}"
  input:
    backgroundColor: "{colors.recessed}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "10px 12px"
  search-field:
    backgroundColor: "{colors.recessed}"
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
    height: "38px"
  search-pill:
    backgroundColor: "{colors.recessed}"
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.pill}"
    padding: "0 16px"
    height: "42px"
    width: "640px"
  nav-link:
    textColor: "{colors.ink}"
    typography: "{typography.nav}"
    rounded: "{rounded.tile}"
    padding: "0 12px"
    height: "46px"
  nav-link-hover:
    backgroundColor: "{colors.hover}"
  nav-link-active:
    backgroundColor: "{colors.control}"
  dialog:
    backgroundColor: "{colors.elevated}"
    textColor: "{colors.ink}"
    rounded: "{rounded.dialog}"
    width: "680px"
  thumb-retention:
    backgroundColor: "{colors.tile-retention}"
    textColor: "{colors.tile-ink}"
    rounded: "{rounded.control}"
    width: "96px"
    height: "54px"
  thumb-upsell:
    backgroundColor: "{colors.tile-upsell}"
    textColor: "{colors.tile-ink}"
    rounded: "{rounded.control}"
    width: "96px"
    height: "54px"
  thumb-acquisition:
    backgroundColor: "{colors.tile-acquisition}"
    textColor: "{colors.tile-ink}"
    rounded: "{rounded.control}"
    width: "96px"
    height: "54px"
---

# Design System: Formosa

## Overview

**Creative North Star: "The Familiar Studio"**

Formosa is a creator-analytics workspace that a CMO already knows how to read. It follows the shape of YouTube Studio's analytics pages on purpose: a top bar with a search pill, a left rail of views, a page title, then cards of numbers, a chart and ranked lists. The familiar path is the point. Nobody has to learn the layout before reading the numbers.

The world is dark by default, set in Roboto, and built from rounded cards (12px) on a near-black canvas. Controls are pills and grey chips. Formosa forest and mint take the place of the reference's red. Light mode is a full second theme, remembered per browser. Density is moderate: a few large figures up front, with lists and tables below them and detail one click away.

Every number shows how sure it is. Demo data says it is synthetic. These rules are part of the look as much as the colors are.

**Key Characteristics:**
- Dark canvas (near-black) with tonal grey layers, not shadows.
- One family, Roboto, in four weights (400, 500, 600, 700).
- Rounded 12px cards with 1px hairlines, pill buttons, grey chips.
- Forest and mint as the brand pair; the binding mint is the accent in dark mode, forest itself in light mode.
- Evidence and tone carried by small colored badges that always contain words.

## Colors

A neutral grey studio with one green accent and a small set of muted status tints.

### Primary
- **Formosa Forest** (`forest`): The binding brand green. Fills the logo mark and the avatar in both themes. In light mode it is also the accent: primary buttons, text links, active icons, focus rings and chart lines.
- **Formosa Mint** (`mint`): The binding brand pale green. Ink on the forest logo mark and avatar. In light mode it is the selected surface (selected question chip, active submit tile, drop target).
- **Formosa Mint** (`accent`, hover `accent-hover`): The dark-mode accent and the binding brand mint (#D9EBE3). Forest is too dark to read on the near-black canvas, so dark mode uses mint for primary buttons, links, active nav icons, focus rings, chart lines and bars. Text on mint fills is forest (`on-accent`). Hover lifts to white.
- **Forest Selected** (`selected`): Dark-mode selected surface: open question chip, active submit tile, drop target hover, nav count bubble.

### Tertiary
- **Tested Green** (`success`, `success-surface`): The Tested badge, the Keep verb, gains, done states.
- **Credited Amber** (`warning`, `warning-surface`): The Credited only badge, the Test verb, the demo data flag, review queue text.
- **Loss Red** (`danger`, `danger-surface`): The Fix verb, losses, explicit intent to leave, form errors. Red is a status, never the brand.
- **Care Blue** (`info`, `info-surface`): The Protect verb and neutral information.
- **Series Purple** (`series-purple`): The second series in trend charts only.
- **Campaign tiles** (`tile-retention`, `tile-upsell`, `tile-acquisition`, ink `tile-ink`): Solid thumbnails in the top campaigns table, one hue per campaign goal, carrying the channel initials.

### Neutral
- **Canvas** (`canvas`): Page background, top bar, sidebar and mobile tab bar.
- **Panel** (`panel`): Cards, KPI strip, tables in cards.
- **Elevated** (`elevated`): Dialogs, drawer, mobile sidebar sheet.
- **Recessed** (`recessed`): Inputs, search fields, expanded detail wells, result boxes, drop zone.
- **Control** (`control`): Resting chips, secondary buttons, badges, active nav link, active KPI tab.
- **Hover** (`hover`): Hover fill for every control and row that has one.
- **Callout** (`callout`): The answer box under the question chips.
- **Ink** (`ink`, `ink-secondary`, `ink-muted`): Primary text, secondary prose, and labels/meta.
- **Hairlines** (`line`, `line-strong`): Card borders and row dividers; input and search-field strokes.
- **Graph grid** (`graph-grid`): Chart gridlines.

The `light-*` tokens are the same roles in light mode. Light mode also sets accent to `forest`, accent-hover to `light-accent-hover`, selected to `mint`, sidebar and elevated to white, on-accent to white, and tile-retention to the light success green.

### Named Rules
**The Forest for Red Rule.** Where the reference uses red, Formosa uses its accent: primary buttons, active marks, chart lines, the live dot. Red appears only as the danger status.

**The Words Before Color Rule.** A status color never stands alone. Every tinted badge says Tested, Credited only, Fix, Test, Protect, Keep, or the intent in words.

**The Labeled Demo Rule.** Synthetic data always shows the amber "Demo data (synthetic)" flag, a 7px dot plus text, in the page head and the sidebar footer.

## Typography

**Display Font:** Roboto (with -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif)
**Body Font:** Roboto (same stack)

**Character:** A plain, legible UI face, self-hosted as one variable file (weights 100 to 900). It is chosen for familiarity, not personality. Hierarchy comes from size and weight.

### Hierarchy
- **Page title** (700, 28px, 1.2): One per view, top left. 24px under 900px.
- **KPI value** (500, 30px, 1.1, tabular figures): Big numbers in KPI tabs and the KPI strip. 24px under 900px. Live panel and refresh figures use the same style at 26px and 24px.
- **Headline** (600, 22px, centered): The one-sentence state of the business above the KPI tabs. 18px under 900px.
- **Section title** (600, 20px): Section heads and dialog titles.
- **Card title** (600, 18px): Every card heading, often with an accent icon.
- **Item title** (500, 15.5px, 1.4): Action rows and list items; 16px for pilot and channel titles.
- **Nav** (400, 15px): Sidebar links; 500 when active.
- **Lede** (400, 14.5px, 1.5): Page descriptions and short prose, held to about 72ch.
- **Body / Control** (400 or 500, 14px): Table cells, inputs, buttons, chips.
- **Meta** (400, 13 to 13.5px, 1.5): Card meta, row explanations, KPI labels.
- **Label** (500, 12.5px): Badges, table headers, form labels, footnotes.
- **Caption** (400, 12px): Source notes and small counts. 11px only for the mobile tab bar.

### Named Rules
**The One Face Rule.** Roboto sets everything: titles, prose, controls, figures and charts. No second family.

**The Tabular Figures Rule.** KPI values and live stats use tabular figures so columns of numbers line up.

## Layout

A fixed app shell. Desktop has a 64px top bar spanning the width, a 240px left rail, and a main column up to 1600px wide, centred, with 40px side padding. The Dashboard splits into a flexible main column and a 320px side rail of live panels, with a 24px gap; the side rail sticks below the top bar. Other views stack cards in one column with 24px between them, or pair two cards side by side.

Spacing runs on 4, 8, 12, 16, 24 and 32px. Cards pad 20px top and bottom, 24px sides. Groups of chips and buttons sit 8px apart.

Responsive behavior has two steps. Under 1200px the side rail drops below the main column as two columns. Under 900px the top bar shrinks to 56px with a menu button, the sidebar becomes a slide-in sheet over a scrim, a five-item bottom tab bar appears, grids go to one column, tables collapse into stacked rows, question chips scroll sideways, and text inputs go to 16px.

### Named Rules
**The Studio Shell Rule.** Every view lives inside the same shell: top bar, left rail, page title with its data flag on the right. New views add cards, not new chrome.

## Elevation & Depth

Tonal layering over a living ground. The page sits on a near-black block-wave backdrop: 22px square blocks with 3px grooves gather in the corners (strongest top-right and bottom-left, quieter behind the logo and sidebar) and sink, darken and fade out toward the middle, which stays plain near-black. Two crossing sine waves raise and lower the blocks (up to 11px plus a 3px base); each block has a lit top, a shaded front face and a 1px bright rim, drawn back to front so nearer blocks overlap. Only the deepest corner blocks pick up a little forest green. It runs at 24 frames a second behind everything. It pauses in hidden tabs and holds still under reduced motion. Above it, depth comes from grey steps: canvas, then panel cards with a 1px hairline, then elevated dialogs. Recessed wells sit darker than the card they are in. The top bar is a translucent canvas tint with a blur, so content and the backdrop stay readable under it.

### Shadow Vocabulary
- **Pop** (`box-shadow: 0 12px 32px rgba(0, 0, 0, 0.5)`, light `rgba(0, 0, 0, 0.14)`): Dialogs, drawer and toast.
- **Hover lift** (`translateY(-2px)` with `0 14px 34px -18px rgba(0, 0, 0, 0.65)` and a stronger hairline): Dashboard cards, campaign cards and channel cards while the pointer is over them. Inside the KPI box the tile contents rise 2px and the value grows 3%. 220ms ease-out; none under reduced motion.

### Named Rules
**The Tonal Lift Rule.** At rest, cards never cast shadows. A layer is raised by a lighter grey and a hairline. A card only gets a shadow while it is hovered (the hover lift) or when it floats over the page (pop).

## Shapes

Rounded everywhere, with radius set by role. Badges and small marks use 6px. Chips, inputs, thumbnails and the range select use 8px. Nav links, submit tiles, channel icons and toasts use 10px. Cards, KPI strips, callouts, detail wells and the drop zone use 12px. Dialogs and the drawer use 14px (the drawer only on its open edge). Buttons, question chips and search fields are pills: radius equal to half the control height (18px on 36px buttons, 20px on 38px fields). Icon buttons, avatars and status dots are circles.

Borders are 1px hairlines. Grouped KPI cells share one rounded outer border and split with internal hairlines. Dashed borders mean "not yet known": the drop zone and a note with no saved label.

### Named Rules
**The Radius by Role Rule.** Pick the radius from the element's role (6, 8, 10, 12, 14 or pill), never a new value.

## Components

### Buttons
Soft and familiar; pills that read as tappable.
- **Shape:** Pill (`pill`), 36px tall, 16px side padding, 14px weight 500, icon gap 8px.
- **Primary:** Accent fill with on-accent text. Used once or twice per card: Identify, Open pilot plan, Run refresh in dialogs.
- **Secondary:** Control grey fill, no border, ink text. The top bar's Run refresh and most card actions.
- **Text:** Accent text with no fill; underline on hover.
- **Icon:** 40px transparent circle; hover fill.
- **Hover / Focus:** Fill steps to the hover token over 150ms. Focus is a 2px accent outline, offset 2px, on every control. Disabled is 50% opacity.

### Chips
- **Filter chips and segmented tabs:** Grey control fill, 8px radius, 32px tall, 14px weight 500. Hover steps to the hover grey. Selected inverts: ink fill with canvas text (white on near-black in dark, near-black on white in light). Counts sit in a small translucent bubble inside the chip.
- **Question chips:** Pill, 36px, with an accent icon. Open state uses the selected surface with accent text; the answer appears below in a callout box.

### Badges
Small 6px-radius tags, 22 to 24px tall, 12.5px weight 500. Grey by default; tinted for evidence (Tested, Credited only), action verbs (Fix, Test, Protect, Keep) and intent (Says they will leave, Might leave, No sign of leaving, Unknown). Reason chips stay grey.

### Cards / Containers
- **Corner Style:** 12px.
- **Background:** Panel grey with a 1px `line` border.
- **Shadow Strategy:** None (see Elevation).
- **Internal Padding:** 20px by 24px; 16px under 900px.
- **Head:** Card title on the left with an optional accent icon, meta or actions on the right, 14px below.

### Overview slides

The centre Dashboard card is a three-slide carousel: Churn (the KPI tiles and trend chart), Pilot forecast, and Budget & results. A pager row sits at the top of the card: a recessed pill group naming each slide (the current one in the selected-chip colours; under 520px only the current name shows), a "2 / 3" count, a quiet Back arrow and a mint Next arrow that wraps around. Slides slide 28px in the direction of travel over 320ms. Pilot forecast reads the scenario saved in the pilot plan: up to six 24px columns of expected cumulative margin (aqua at 55%, full strength on the hovered or chosen month, value on that cap only) against a 2px pilot-cost line, two ring meters (chance it pays off, chance the test spots the effect; aqua fill on a 20% aqua track), and cost and payback facts. Every line says it is simulated. Budget & results shows a 28px segmented bar of spend by goal with 2px gaps (retention aqua, existing customers blue, acquisition amber, in that fixed order; validated with the dataviz checker in both themes), then diverging horizontal bars of profit after costs for tested campaigns only (green right of zero, red left, signed values at the tip). Untested campaigns are listed by name with their evidence type, never charted as results.

### KPI tabs
The Dashboard's signature. Four cells in one rounded box, each with a label, a big value and a change pill. Clicking a cell switches the chart below; the active cell gets the control fill and a 3px accent bar along its bottom edge. The fourth cell (customers who may leave) is a link that opens Support notes, not a chart switch. The box reflows by the width of its card, not the window (a container query): four across when the card is wider than 760px, two by two below that. The Support notes KPI strip follows the same rule.

### Change pills
A rounded pill with an up or down arrow, the amount and a muted "vs <month>". The colour says whether the change is good news, not which way it went: green surface for good (churn down, earnings up), red for bad (churn up), grey when the change is neither (spend). The direction is always spelled out for screen readers.

### Focus lens
Focus mode is on by default, with a switch at the top right of the Dashboard. Hovering only lifts a widget slightly. Clicking a number tile (which also switches the chart to that measure), the Support notes panel or its details button opens the lens. Everything else (sidebar, top bar, other cards) blurs and fades. The lifted card is 440px wide on the elevated surface with a soft deep shadow and a close button. It holds the value and change pill, a semi-circle gauge (16px stroke, green or red by news, neutral otherwise, needle dot at the reading, end labels below), two short fact lines and one action. Up to four detail chips sit on a half circle around the card, on whichever side has room; under 720px they sit inside the card as a two-column grid. The card fades and rises in over 280ms, the gauge arc draws over 700ms, and chips follow 45ms apart. A click outside, the close button, Escape or a resize closes it, and focus returns to the widget that opened it. Under reduced motion it appears without animation. Gauges only show ratios the data supports (position within the observed range, share tested, share of notes); never invent a target.

### Campaign canvas

A free-roam board (`#canvas`) on a plain canvas surface with faint grey dots that scale with zoom; the block-wave backdrop does not show through it. Four stage clusters run left to right: Audiences & data, Planning (info tint), Testing (warning tint, slow breathing ring) and In review (success tint), each with a numbered step and a count. Blocks are 248px cards with a kind, title, one meta line, two figures (green or red only for good or bad news), and a three-segment stage track whose current segment pulses. Testing blocks carry a "Running" chip. Suggested links are drawn from the data as slowly flowing dashes; exclusions are red dots; links she makes are mint dots. Dragging a block onto another opens a short command menu (target, exclude, add to pilot, compare); dragging a campaign or the pilot into another cluster asks to move its stage. A click opens the inspector panel with figures, connections, a "Connect to" select (the keyboard path), stage moves and pause. Arrow keys nudge a focused block. Every change is labelled mockup and stays in the browser.

### Top campaigns table
Rank, a 96 by 54px colored thumbnail with channel initials, the campaign name and meta, then right-aligned figures with a certainty badge. Header text is muted 12.5px; rows split by hairlines with no zebra fill. Under 900px the header hides and figures move under the name.

### Inputs / Fields
- **Style:** Recessed fill, 1px `line-strong` stroke, 8px radius, 10px by 12px padding. Search and select fields are 38px pills.
- **Focus:** Border turns accent with a 1px accent ring.
- **Error:** A danger-surface box with danger text and an icon, below the field.

### Navigation
- **Top bar:** Logo (forest mark with mint icon, bold lowercase "formosa" wordmark), a centered 640px search pill with a Ctrl K hint, then Run refresh, Submit data, theme and help icons, and the avatar. The menu button at the far left collapses or expands the sidebar on desktop and opens the sheet on phones.
- **Sidebar:** Profile block (large forest avatar, workspace name), grouped links 46px tall with 10px radius and 22px icon gap. Hover is the hover grey; active is the control grey, weight 500, accent icon. A count bubble uses selected surface and accent text. The data flag sits in the sidebar footer. Collapsed (remembered per browser), the rail is 80px: a 40px avatar, hairline group dividers, and 64px-tall links with the icon above a 10.5px short label (Notes, Pilot, Data), full names as tooltips and accessible names, and the count bubble on the icon's corner. The sidebar is transparent so the backdrop runs under it.
- **Mobile:** Bottom tab bar of five views, 56px tall, 11px labels, accent icon when active; full nav in a slide-in sheet.

### Dialogs
Elevated surface, 14px radius, pop shadow, 680px wide for Submit data and Run refresh. Submit data has a row of five kind tiles (10px radius; active gets an accent border and selected fill) and a dashed drop zone. Run refresh shows numbered step dots that fill with accent when done, then a four-cell result box like the KPI strip.

### Motion
Ease-out (`cubic-bezier(0.16, 1, 0.3, 1)`). Fills change over 150ms. Revealed panels (answers, action detail, results) rise 4px and fade in over 200ms. The mobile sheet slides in over 240ms. Reduced motion removes the rise.

## Do's and Don'ts

### Do:
- **Do** use the accent token for every brand-colored mark so dark mode gets mint and light mode gets forest.
- **Do** keep forest and mint as the logo mark and avatar pair in both themes.
- **Do** put a worded badge next to every figure whose certainty matters: Tested or Credited only.
- **Do** show unknown values as words ("Not measured yet") or a dash, never as zero.
- **Do** keep credited sales and planned outcomes out of earned-after-costs totals; give them their own line and badge.
- **Do** show the amber "Demo data (synthetic)" flag whenever demo data is loaded.
- **Do** say on any upload surface that the file stays in this browser.
- **Do** invert a grey chip (ink fill, canvas text) to show it is selected.
- **Do** check every new screen in both dark and light mode.

### Don't:
- **Don't** use red as a brand or accent color. Red means a loss or a problem.
- **Don't** use forest (#064d36) as text or a fill on dark surfaces beyond the logo mark and avatar; it does not read on the near-black canvas.
- **Don't** copy or name the reference product's logo, icons or color tokens.
- **Don't** add shadows to cards or panels.
- **Don't** use square corners or invent radius values outside the scale.
- **Don't** add a second typeface.
- **Don't** let a tinted badge carry meaning by color alone.
- **Don't** show a channel or data source as connected when it is not.
