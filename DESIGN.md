---
name: AgentDiff
description: A measuring-instrument datasheet for benchmarking coding agents.
colors:
  paper: "#f4f5f7"
  sheet: "#ffffff"
  ink: "#101216"
  body: "#262b33"
  muted: "#4c5665"
  faint: "#68707d"
  hair: "#d9dce1"
  blueprint: "#1e40d8"
  blueprint-deep: "#17308f"
  delta-up: "#137547"
  delta-down: "#c81e1e"
  selection: "#c7d2fe"
  row-hover: "#eef1f6"
typography:
  display:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "clamp(36px, 4.6vw, 56px)"
    fontWeight: 800
    lineHeight: 1.04
    letterSpacing: "-0.03em"
  headline:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "clamp(25px, 3vw, 33px)"
    fontWeight: 800
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "16.5px"
    fontWeight: 700
  sheet-title:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 800
    letterSpacing: "0.01em"
  wordmark:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "21px"
    fontWeight: 800
    letterSpacing: "-0.02em"
  micro:
    fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 400
    letterSpacing: "0"
  lead:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "18.5px"
    fontWeight: 400
    lineHeight: 1.62
  body:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "17px"
    fontWeight: 400
    lineHeight: 1.62
  small:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: 1.62
  control:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "15.5px"
    fontWeight: 700
  column-label:
    fontFamily: "Libre Franklin, -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 700
  data:
    fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "13.5px"
    fontWeight: 400
  code:
    fontFamily: "JetBrains Mono, ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: 1.75
rounded:
  control: "2px"
spacing:
  xs: "8px"
  sm: "12px"
  md: "18px"
  lg: "26px"
  xl: "48px"
  gutter: "28px"
  section: "44px"
components:
  button-ink:
    backgroundColor: "{colors.ink}"
    textColor: "#ffffff"
    typography: "{typography.control}"
    rounded: "{rounded.control}"
    padding: "12px 20px"
  button-ink-hover:
    backgroundColor: "{colors.blueprint-deep}"
    textColor: "#ffffff"
  button-line:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    typography: "{typography.control}"
    rounded: "{rounded.control}"
    padding: "12px 20px"
  button-line-hover:
    textColor: "{colors.blueprint}"
  results-sheet:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.body}"
    padding: "20px 22px 16px"
  table-head:
    textColor: "{colors.ink}"
    typography: "{typography.column-label}"
  table-row-hover:
    backgroundColor: "{colors.row-hover}"
  delta-negative:
    textColor: "{colors.delta-down}"
  delta-positive:
    textColor: "{colors.delta-up}"
  code-listing:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.body}"
    typography: "{typography.code}"
    padding: "18px 20px"
  copy-button:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "4px 12px"
---

# Design System: AgentDiff

## Overview

**Creative North Star: "The Calibration Datasheet"**

The page is the front matter of a measuring instrument: cool gray paper, white specification sheets, ink rules that behave like printed table rules, and one saturated blueprint blue marking where you are and what is a link. Nothing is decorated to look important; importance is carried by rule weight, column alignment and the size of the number.

Proof precedes persuasion. The first viewport is a two-column datasheet — the question on the left, a real recorded experiment on the right — and the results table, not the headline, is the widest element. Every figure in it is a value the harness actually recorded (experiment `exp_20261212_191757_b40247`), followed by the honest note that one paired task is insufficient evidence. The visual system exists to make that note look like part of the instrument rather than a disclaimer bolted on.

Provenance: one file, `site/index.html` with inline CSS and two small scripts, no build step and no external requests. Libre Franklin (400/600/800) and JetBrains Mono (400/600) are self-hosted WOFF2 fetched through the skill's font-fetch; all imagery is type and rules; the favicon is inline SVG in the same three colors. Motion is a single 0.62s rule draw, disabled under `prefers-reduced-motion`.

**Key Characteristics:**
- Paper `#f4f5f7` ground, white sheets, ink `#101216` rules; no shadows anywhere.
- One structural accent, blueprint `#1e40d8`, at page scale (3px section rules, links, data labels).
- Booktabs table grammar: 2.5px top and bottom rules, 1.5px header rule, 1px hair separators.
- Grotesque headlines at weight 800 with tight negative tracking; mono only for measured values, code and identifiers.
- Green and red reserved for signed metric deltas inside tables.
- Square surfaces; 2px radius only on pressable controls.

## Colors

A near-neutral cool gray stock interrupted by one saturated blue; color encodes position and evidence, never mood.

### Primary
- **Blueprint** (#1e40d8): the only structural color — 3px section rules, links, step numbers `1 · Plan`, prompt markers `$`, reference brackets `[1]`, "verified" status labels, focus outlines.
- **Blueprint Deep** (#17308f): the darker register of the same blue, used only for link hover and the ink-button hover fill.

### Secondary
- **Delta Up** (#137547): positive metric deltas inside tables.
- **Delta Down** (#c81e1e): negative metric deltas inside tables. The recorded data currently yields only negatives, so the sheet reads red; the green token stays defined for the opposite sign.

### Neutral
- **Paper** (#f4f5f7): page ground behind every sheet.
- **Sheet** (#ffffff): surfaces that sit on the paper — masthead, results sheet, code listing, copy-button fill.
- **Ink** (#101216): headlines, wordmark, 2px enclosures, table bookends, ink-button fill.
- **Body** (#262b33): running copy, table cells, code text.
- **Muted** (#4c5665): sub-head, section ledes, step descriptions, sheet footnote, footer.
- **Faint** (#68707d): tertiary small print — under-CTA note, experiment id, code comments, DOI lines.
- **Hair** (#d9dce1): 1px interior rules — row separators, step dividers, sheet-foot top, reference rows.
- **Row hover** (#eef1f6): table row background on hover, the only other surface tint.
- **Selection** (#c7d2fe): text selection, the only place blue appears as a wash.

### Named Rules
**The One Blue Rule.** `#1e40d8` is the only structural color on the page. A second accent is a redesign, not an addition.

**The Delta-Only Rule.** Green and red color signed metric deltas inside table cells and nothing else. Status words, badges and borders stay ink or blueprint.

**The No Wash Rule.** Blue appears as rules, type, focus rings and text selection — never as a panel fill, gradient or badge background.

## Typography

**Display / Body / Label-Mono Fonts:** Libre Franklin (400/600/800) for language and JetBrains Mono (400/600) for measured values, both self-hosted WOFF2; system stacks follow for fallback only. The grotesque is set tight and heavy at display sizes and completely neutral in body copy; the mono is a measuring tool, not a costume. Both files are variable (Libre Franklin wght 100–900, JetBrains Mono 400–800) but declared as fixed faces, so a declared weight of 700 — titles, controls, column labels — resolves to the 800 instance.

### Hierarchy
- **Display** (800, clamp 36–56px, line-height 1.04, tracking −0.03em, `text-wrap: balance`): the single h1, and nothing else.
- **Headline** (800, clamp 25–33px, tracking −0.02em): section h2. Size, weight and tracking only; leading is inherited from body.
- **Title** (700, 16.5px, ink): step headings inside the method grid.
- **Sheet title** (800, 15px, tracking 0.01em): the results-sheet label, "Recorded experiment".
- **Lead** (400, 18.5px, muted, measure 46ch): the hero sub-sentence; section ledes run at body size with a 70ch measure.
- **Body** (400, 17px, line-height 1.62): running copy; step and reference body text drops to 14.5px, small print to 13.5px and the under-CTA note to 14px.
- **Control** (700, 15.5px): both hero buttons.
- **Column label** (700, 13px, ink, left aligned): table headers, title case — never uppercase, never letter-spaced.
- **Data** (400, 13.5px mono, `tabular-nums`, right aligned, nowrap): every comparable figure — deltas, percentages, token counts, durations, scanner scores.
- **Code** (400, 13.5px mono, line-height 1.75): quickstart listing; inline code sits at 0.92em of its context.

### Named Rules
**The Two-Register Rule.** Libre Franklin sets language; JetBrains Mono sets numbers, identifiers and code. Mono never sets a sentence, and a measured value is never set in sans.

**The Tight Display Rule.** Display tracking is −0.03em and headline tracking −0.02em. Body copy is not tracked at all.

**The Tabular Figures Rule.** Any figure a reader might compare sits in mono with `font-variant-numeric: tabular-nums`, right aligned in its column, on a non-breaking line.

## Layout

One container: `.wrap` at 1160px with 28px side padding, used by masthead, main and footer. There are no nested max-widths except the 46ch sub-head and 70ch section ledes.

The first viewport is a 5fr / 6fr grid with a 48px gap, 56px top and 64px bottom padding, items aligned to start: question on the left, proof sheet on the right, so the results table is the wider column. Below 980px it stacks to one column with a 36px gap.

The masthead is a baseline-aligned flex row — wordmark, mono version line, nav pushed right with 24px gaps — over a 3px ink rule, with 16px / 13px vertical padding. Below 720px the nav keeps only its last link.

Each section opens with a 3px blueprint rule, then the h2 (14px above, 12px below), then a 70ch muted lede with 24px beneath, inside 26px / 44px section padding. The method sequence is a four-column grid under a 1.5px ink rule, columns divided by 1px hair with 18px padding; it becomes 2×2 at 900px (dropping the third step's left border) and a single column at 560px, where dividers flip to 1px top borders.

Tables are full width inside scroll wrappers that carry `tabindex="0"`, `role="region"` and a label; wrappers enforce a 620px minimum table width except inside the results sheet, which gives the table full width and stays at 0 minimum. The footer closes on a 3px ink rule with 40px top margin and 22px / 40px padding.

Recurring spacing values: 8, 10, 12, 16, 18, 20, 22, 24, 26, 28, 36, 40, 44, 48, 56, 64px.

### Named Rules
**The Wider Proof Rule.** In the first viewport the evidence column is wider than the argument column (6fr vs 5fr). Reversing that makes the page a pitch.

**The One Container Rule.** A single 1160px wrap owns all page margins; components align to that line, not to their own grids.

**The Rule-Opens Rule.** Every section begins with its intact 3px blueprint rule before any heading. The rule is structure, not an ornament to skip.

## Elevation & Depth

Completely flat: the stylesheet declares no `box-shadow`, no `filter`, and no `backdrop-filter`. Depth is a two-step tonal stack — `#f4f5f7` paper below, `#ffffff` sheet above — separated by borders and rule weight. The results sheet and the code listing read as raised because a 2px ink frame encloses them, not because anything casts.

**Shadow Vocabulary:** none. There is no elevation token to reach for; if a surface needs separation it gets a rule, a border, or the paper/sheet step.

**Rule weights carry hierarchy:**
- 3px ink — page boundaries: masthead bottom, footer top.
- 3px blueprint — section openings.
- 2.5px ink — table top and bottom bookends.
- 2px ink — sheet, listing and button enclosures.
- 1.5px ink — table header underline, steps top rule, copy-button border.
- 1px hair — interior separations: rows, step columns, sheet footnote, reference entries.

**Motion:** one animation. Section rules draw in from the left once (`scaleX(0)` → `scaleX(1)`, 0.62s, `cubic-bezier(.16,1,.3,1)`), triggered at 12% viewport entry and unobserved after firing. Smooth scrolling is on. Both are disabled under `prefers-reduced-motion`. Hover and focus resolve instantly — no `transition` is declared anywhere.

### Named Rules
**The Flat Sheet Rule.** No shadows, glows or lifted cards. Separation is paper against sheet plus the rule weights above.

**The Weight Means Depth Rule.** Heavier rules enclose, lighter rules divide. A 1px hairline never frames a surface, and a 3px rule never separates two rows.

**The Rule Draws Once Rule.** Structural motion is one horizontal draw per section rule, once, on first entry. No loops, no parallax, no staggered entrances.

## Shapes

Square everywhere, by default and by intent. The only radius in the build is 2px, on `.btn` and `.copy-btn` — pressable controls, nothing else. No pills, circles, clipped corners or avatar shapes.

Form language is the rectangle and the horizontal rule: the results sheet and code listing are 2px ink frames on white, buttons are 2px ink frames with a 2px fill or an empty interior, and the reference list is numbered by mono brackets `[1]` in a fixed 44px column rather than by bullets. Text arrows (`↗` in the nav, `↓` in the sheet footnote) are the only marks beyond rules and brackets; there are no icon files or glyph sets.

### Named Rules
**The Two-Pixel Rule.** 2px is the only radius, and only on something a pointer can press. Every surface, table and panel stays square.

**The Bracket Rule.** Ordered references are counted by a mono `[n]` in blueprint, aligned in a 44px gutter. Bullets and glyph markers do not appear.

## Components

**Masthead.** A white band closed by a 3px ink rule. Wordmark is "AgentDiff" at 21px/800 with −0.02em tracking, ending in a blueprint period; the version line is 12.5px mono in muted; nav links are 15px/600 ink with 24px gaps. Hover turns a nav link blueprint and underlines it. Below 720px only the GitHub link survives.

**Buttons.** Two variants, identical geometry: 12px × 20px padding, 15.5px/700, 2px radius, 2px ink border so both occupy the same box. Ink button fills `#101216` with white text and turns `#17308f` on hover (border matching). Outline button is transparent with ink text and border, turning blueprint on hover. Focus-visible is a 2px blueprint outline at 3px offset; the current stylesheet declares no transition, so hover swaps instantly.

**Results sheet (signature).** White, 2px ink frame, 20px/22px/16px padding. Header row: 15px/800 ink title on the left, mono 13px faint experiment id on the right. Inside, a four-column booktabs table (metric, baseline, candidate, delta). The footnote is 13.5px muted above a 1px hair rule, opens with the verdict in ink bold — here "Insufficient evidence to establish a reliable improvement (paired tasks: 1)" — and ends in a blueprint link. The footnote is part of the component, not an optional caption.

**Booktabs tables.** 15px body, `border-collapse: collapse`. `thead th`: 2.5px ink top rule, 1.5px ink bottom rule, 13px/700 ink, left aligned, 8px × 10px padding; numeric headers right aligned. `tbody td`: 9px × 10px padding, 1px hair bottom border, top aligned. Last row closes with a 2.5px ink rule. Rows hover to `#eef1f6`. Numeric cells use the data token; positive deltas take green 600, negative red 600, non-applicable values stay in body ink. Scroll wrappers scroll horizontally and take a 2px blueprint focus outline at 2px offset.

**Section opener.** 3px blueprint rule (`transform-origin: left`), h2, lede with `strong` promoted to ink. The rule animates once as described under Elevation.

**Steps grid.** Four numbered steps under a 1.5px ink rule, separated by 1px hair. The counter is mono 600, 13px, blueprint, formatted `1 · Plan`; the heading is 16.5px/700 ink with 6px margins; the description is 14.5px muted.

**Reference list.** `counter-reset` list, each entry a 44px / 1fr grid with 13px gaps, separated by 1px hair and 13px vertical padding. Marker is mono 13px 600 blueprint; citation 600 ink; venue and use-note muted at 14.5px; links and DOI lines mono 12.5px, blueprint for links and faint for DOIs.

**Code listing and Copy button.** White panel with a 2px ink frame, 18px × 20px padding, mono 13.5px at 1.75 leading, faint comments and blueprint `$` prompts. The Copy button is absolutely placed 10px from the top-right: white, 1.5px ink border, 2px radius, 12.5px/700 sans, 4px × 12px padding, inverting to ink fill with white text on hover. Its label returns to "Copy" after 1600ms.

**Footer.** 3px ink top rule, 13.5px muted line naming version, licence and the two self-hosted faces, with links pushed right in ink 600 turning blueprint and underlined on hover.

### Named Rules
**The Doubt Stays Attached Rule.** A results sheet always ships with its evidence line — sample size, configuration and any failure that occurred. A table without its caveat is an incomplete component.

**The Frame-Or-Fill Rule.** A pressable or enclosed surface is either a 2px ink frame on white or a 2px ink frame filled with ink. There is no third button style.

## Do's and Don'ts

### Do:
- **Do** keep the page flat: `#f4f5f7` paper, `#ffffff` sheets, 2px `#101216` frames, zero `box-shadow`.
- **Do** open every section with the 3px `#1e40d8` rule before its h2.
- **Do** set comparable numbers in JetBrains Mono 13.5px with `tabular-nums`, right aligned.
- **Do** hold the first viewport to 5fr / 6fr so the evidence column stays wider than the copy.
- **Do** ship the insufficient-evidence line inside the results sheet, in ink, above the footnote rule.
- **Do** keep 2px radius on pressable controls only, and 2px ink borders on both button variants.
- **Do** keep focus visible as a 2px `#1e40d8` outline at 3px offset (2px inside scroll wrappers).
- **Do** give scrollable tables `tabindex="0"`, `role="region"` and a label.
- **Do** publish recorded experiment ids and figures; tables carry real runs, never placeholder samples.

### Don't:
- **Don't** add a second accent color; keep `#1e40d8` as the only structural chromatic voice.
- **Don't** use `#137547` or `#c81e1e` outside signed delta cells — not on status words, badges, borders or links.
- **Don't** add shadows, glows, gradients, noise or textured backgrounds.
- **Don't** raise radius past 2px or introduce pills, circles, avatars or clipped panels.
- **Don't** set prose in JetBrains Mono or measured values in Libre Franklin.
- **Don't** add a third typeface or any external font/script request; the page must work offline from `site/`.
- **Don't** add imagery, illustrations or icon sets; type and rules are the whole visual vocabulary.
- **Don't** uppercase or letter-space small labels into eyebrows or kickers above headings.
- **Don't** add motion beyond the one section-rule draw; no hover transitions, parallax or count-ups.
- **Don't** fill a panel with blue or invert the page to dark; the world is paper.
