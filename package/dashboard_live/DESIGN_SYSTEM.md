# Dashboard Design System

A complete spec for rebuilding this dashboard's look and behaviour in another project. It covers the theme, colours, typography, icons, layout, components, charts, tabs, data flow and interaction details. It is domain-neutral: swap the labels and data for your own.

The original is a single `index.html` with inline CSS and vanilla JavaScript (no framework, no chart library, no icon font, no build step). All charts are hand-built inline SVG. Keep it that way to match the feel: fast, light, crisp.

---

## 1. Design language

- **Style:** Apple macOS / iOS "glass" look. Frosted translucent cards over a soft, colour-glowing background, SF system font, large tight headings, generous rounding, very thin hairline borders, soft layered shadows.
- **Mood:** calm and premium. Mostly neutral greys with one **gold** brand accent. Status colours (green, red, orange, blue, purple) appear only in pills, numbers, meters and charts.
- **Light and dark:** both are first-class. The page follows the OS setting by default, and a toggle button overrides it (remembered in `localStorage`).
- **Density:** information-rich but airy. Cards use 20–22px padding, 18px grid gaps and 30px between sections.
- **Numbers:** always tabular figures (`font-variant-numeric: tabular-nums`) so columns of digits don't jitter as they update.
- **Motion:** subtle only. Fade-in on page switch, 1px lift on card hover, pulsing "live" dot, and animated meter/ring fills.

---

## 2. Design tokens (copy verbatim)

```css
:root {
  --bg: #f5f5f7; --bg-glow-1: rgba(0,122,255,.10); --bg-glow-2: rgba(255,159,10,.08);
  --glass: rgba(255,255,255,.72); --glass-strong: rgba(255,255,255,.86); --stroke: rgba(0,0,0,.06);
  --text: #1d1d1f; --text-2: #6e6e73; --text-3: #aeaeb2; --fill: rgba(120,120,128,.12); --fill-2: rgba(120,120,128,.20);
  --green: #34c759; --red: #ff3b30; --blue: #007aff; --orange: #ff9500; --gold: #c9a227; --purple: #af52de;
  --shadow: 0 1px 1px rgba(0,0,0,.02), 0 8px 24px rgba(0,0,0,.06), 0 24px 60px rgba(0,0,0,.04);
  --radius: 22px;
  --sans: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Helvetica Neue", Helvetica, Arial, sans-serif;
  --mono: "SF Mono", ui-monospace, Menlo, monospace;
}
/* Dark: follows the OS unless the user forced light */
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #000; --bg-glow-1: rgba(10,132,255,.20); --bg-glow-2: rgba(255,159,10,.10);
    --glass: rgba(28,28,30,.68); --glass-strong: rgba(44,44,46,.80); --stroke: rgba(255,255,255,.08);
    --text: #f5f5f7; --text-2: #98989d; --text-3: #636366; --fill: rgba(120,120,128,.24); --fill-2: rgba(120,120,128,.36);
    --green: #30d158; --red: #ff453a; --blue: #0a84ff; --orange: #ff9f0a; --gold: #e3c15b; --purple: #bf5af2;
    --shadow: 0 1px 1px rgba(0,0,0,.3), 0 12px 40px rgba(0,0,0,.45);
  }
}
/* Dark forced by the toggle (same values as above) */
:root[data-theme="dark"] { /* ...repeat the dark block... */ }
```

### Colour roles

| Token | Light | Dark | Used for |
|---|---|---|---|
| `--bg` | `#f5f5f7` | `#000` | Page background |
| `--bg-glow-1` | blue 10% | blue 20% | Top-left radial glow |
| `--bg-glow-2` | orange 8% | orange 10% | Top-right radial glow |
| `--glass` | white 72% | `#1c1c1e` 68% | Cards, sidebar, inputs |
| `--glass-strong` | white 86% | `#2c2c2e` 80% | Active tab, active chip, sticky table header |
| `--stroke` | black 6% | white 8% | Hairline borders and dividers (0.5px) |
| `--text` / `--text-2` / `--text-3` | `#1d1d1f` / `#6e6e73` / `#aeaeb2` | `#f5f5f7` / `#98989d` / `#636366` | Primary, secondary (labels), faint (hints, empty states) |
| `--fill` / `--fill-2` | grey 12% / 20% | grey 24% / 36% | Neutral pills, meter tracks, hover rows, buttons |
| `--green` | `#34c759` | `#30d158` | Positive, OK, live, up |
| `--red` | `#ff3b30` | `#ff453a` | Negative, error, down |
| `--blue` | `#007aff` | `#0a84ff` | Info, links, neutral progress, "open" rows |
| `--orange` | `#ff9500` | `#ff9f0a` | Warnings, caution, "paper / test" mode |
| `--gold` | `#c9a227` | `#e3c15b` | **Brand accent**: active tab icon, active chip border, version pill, progress bars |
| `--purple` | `#af52de` | `#bf5af2` | Rare special state (e.g. "paused") |

These are Apple's system colours, so the palette feels native on a Mac.

### Page background

```css
body {
  min-height: 100vh; font-family: var(--sans); color: var(--text); background: var(--bg);
  -webkit-font-smoothing: antialiased; font-size: 14px; letter-spacing: -.01em;
  background-image: radial-gradient(1200px 600px at 10% -10%, var(--bg-glow-1), transparent 60%),
                    radial-gradient(900px 500px at 100% 0%, var(--bg-glow-2), transparent 60%);
  background-attachment: fixed;
}
```

The two fixed radial glows (blue top-left, warm orange top-right) give the glass something to blur.

---

## 3. Typography

System font stack only (`--sans`), with `--mono` for logs and inline code. Base size 14px with letter-spacing -0.01em. Larger text gets tighter tracking.

| Role | Size | Weight | Tracking | Notes |
|---|---|---|---|---|
| Page title `h1` | 30px | 700 | -0.03em | margin `0 0 4px 4px` |
| Page subtitle `p.sub` | 13px | 400 | — | `--text-2`, 20px below |
| Section title `h2` | 22px | 700 | -0.025em | Can hold a `<small>` (13px, 500, `--text-2`) on the same baseline |
| Card title `.card h2` | 15px | 600 | -0.01em | |
| Brand name | 17px | 600 | -0.02em | |
| Hero number `.big` | 40px | 600 | -0.035em | line-height 1.1 |
| KPI number `.mid` / `.kpi .value` | 26px | 600 | -0.03em | line-height 1.15 |
| Small stat value `.stat .v` | 16px | 600 | -0.02em | |
| Label `.label` | 12px | 500 | — | `--text-2`, sits above numbers |
| Footnote `.sub` / `.kpi .foot` | 13px | 400 | — | `--text-2`, 6px above |
| Table body / header | 13px / 12px | 400 / 500 | — | Header in `--text-2` |
| Logs | 12px mono | — | — | line-height 1.5 |

Utility classes: `.num` (tabular figures), `.up` (green), `.down` (red), `.muted` (`--text-2`), `.faint` (`--text-3`).

---

## 4. Layout

```
┌──────────────┬─────────────────────────────────────────────┐
│ SIDEBAR 236px│ MAIN (max-width 1320px, centred)            │
│ (sticky,     │  padding 28px 24px 60px                     │
│  full height,│  h1 + p.sub                                 │
│  glass)      │  [alert banners]                            │
│ brand        │  hero grid of cards                         │
│ status pills │  .sec (30px top margin) h2 + grid of cards  │
│ tab buttons  │  ...                                        │
│ ...          │                                             │
│ footer: sync │                                             │
│  pill + theme│                                             │
└──────────────┴─────────────────────────────────────────────┘
```

```css
.app { display: grid; grid-template-columns: 236px 1fr; min-height: 100vh; }
aside { position: sticky; top: 0; height: 100vh; padding: 16px 12px; display: flex; flex-direction: column; gap: 4px;
  background: var(--glass); border-right: .5px solid var(--stroke);
  backdrop-filter: saturate(180%) blur(24px); -webkit-backdrop-filter: saturate(180%) blur(24px); }
main { max-width: 1320px; width: 100%; margin: 0 auto; padding: 28px 24px 60px; }
.sec { margin-top: 30px; }
```

### Grid presets (all `display: grid; gap: 18px`)

| Class | Columns | Use |
|---|---|---|
| `.g-hero` | `1.3fr 1fr 1fr 1fr 1fr` | Top KPI row; the first card is wider and holds the headline number |
| `.g-2` / `.two` | `1fr 1fr` | Paired cards |
| `.g-3` | `2fr 1fr` | Main panel plus side panel |
| `.g-eq3` | `repeat(3, 1fr)` | Three equal cards |
| `.kpis` | `repeat(auto-fit, minmax(210px, 1fr))` | KPI strip, wraps naturally (18px margin below) |

### Responsive breakpoints

- **≤ 1100px:** `.g-hero` becomes 2 columns; `.g-3` becomes 1 column.
- **≤ 900px:** `.g-hero`, `.g-2`, `.g-eq3` and `.two` all become 1 column.
- **≤ 820px:** the sidebar stops being sticky and stacks above the content (`.app` becomes 1 column).
- Viewport meta includes `viewport-fit=cover`, and `<meta name="color-scheme" content="light dark">` is set.

---

## 5. Sidebar

From top to bottom:

1. **Brand**: a 22×22 rounded square (radius 7px) filled with a gold metallic gradient, followed by the app name.
   ```css
   .brand { font-weight: 600; font-size: 17px; letter-spacing: -.02em; display: flex; align-items: center; gap: 8px; padding: 4px 10px 12px; }
   .brand i { width: 22px; height: 22px; border-radius: 7px; display: inline-block;
     background: linear-gradient(135deg, #ffd66b, #c9a227 55%, #8e8e93); box-shadow: inset 0 1px 0 rgba(255,255,255,.5); }
   ```
2. **Status pills row** (wraps, 6px gap): environment (blue pill with a dot), session state (green with a pulsing dot when active, orange when not), a live clock (`.num`, updates every second), and a gold version pill (turns red when something is off).
3. **Tab buttons**: icon plus label, with an optional right-aligned badge (`margin-left: auto`), e.g. the readiness tab shows a count of problems or a ✓.
4. **Footer** (`margin-top: auto`, pinned to the bottom): a "Synced HH:MM:SS" pill (green with a live dot, or red "unreachable") and a round theme toggle button showing `◐`.

```css
.tab { display: flex; align-items: center; gap: 10px; padding: 9px 10px; border-radius: 12px; color: var(--text-2); cursor: pointer;
  font: inherit; font-weight: 500; border: 0; background: none; text-align: left; width: 100%; transition: background .2s, color .2s; }
.tab:hover { background: var(--fill); color: var(--text); }
.tab.on { background: var(--glass-strong); color: var(--text); box-shadow: var(--shadow); }
.tab svg { width: 17px; height: 17px; flex: none; }
.tab.on svg { color: var(--gold); }            /* active icon turns gold */
.side-foot { margin-top: auto; padding: 8px; display: flex; align-items: center; justify-content: space-between; gap: 8px; }
button.theme { border: 0; background: var(--fill); color: var(--text); width: 30px; height: 30px; border-radius: 50%; cursor: pointer; font-size: 14px; }
```

---

## 6. Icons

No icon library. Every icon is an inline SVG with `viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"`, i.e. Feather/Lucide-style outline icons. They inherit colour from the text (grey by default, gold when the tab is active) and render at 17×17px.

| Tab | Meaning | SVG inner markup |
|---|---|---|
| Overview | Dashboard tiles | `<rect x="3" y="3" width="7" height="9" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/><rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="16" width="7" height="5" rx="2"/>` |
| History | Clock with a back arrow | `<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5M12 7v5l3 2"/>` |
| Readiness | Shield with a tick | `<path d="M9 12l2 2 4-4"/><path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>` |
| Logs | Text lines | `<path d="M4 6h16M4 12h16M4 18h10"/>` |
| Account | Card / wallet | `<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M7 15h3"/>` |
| Docs | Book | `<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20V3H6.5A2.5 2.5 0 0 0 4 5.5z"/>` |

Full example:

```html
<button class="tab on" data-tab="overview">
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
    <rect x="3" y="3" width="7" height="9" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/>
    <rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="16" width="7" height="5" rx="2"/>
  </svg>Overview
</button>
```

### Glyph icons (Unicode, no SVG)

| Glyph | Use |
|---|---|
| `◐` | Theme toggle |
| `▲` / `▼` | Up/down direction, in green/red text or pills |
| `✓` `!` `✕` `–` | Status check circles: ok / warn / bad / not applicable |
| `⚠` | Alert banners and mismatch pills |
| `↗` | External link suffix |
| `·` | Separator inside sub-lines (`a · b · c`) |
| `−` (U+2212) | Proper minus sign for negative numbers (not a hyphen) |
| `—` | Placeholder for missing values |

### Coin / avatar badge

A 28px circle with a metallic radial gradient and a 3-letter code (11px, 700, dark text). It sits before a title in `.sym` headers.

```css
.sym { font-size: 15px; font-weight: 600; display: flex; align-items: center; gap: 8px; }
.coin { width: 28px; height: 28px; border-radius: 50%; display: grid; place-items: center; font-size: 11px; font-weight: 700; color: #1d1d1f;
  background: radial-gradient(circle at 30% 30%, #fff1b8, #e3c15b 45%, #a8841c); flex: none; }
```

To change the hue for other items, keep the 3-stop structure (light highlight, mid tone, dark edge).

---

## 7. Components

### Card (glass)

```css
.card { background: var(--glass); border: .5px solid var(--stroke); border-radius: var(--radius);
  box-shadow: var(--shadow); padding: 20px 22px; position: relative; overflow: hidden;
  backdrop-filter: saturate(180%) blur(30px); -webkit-backdrop-filter: saturate(180%) blur(30px);
  transition: transform .25s ease, box-shadow .25s ease; }
.card:hover { transform: translateY(-1px); }
.card::before { content: ""; position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
  background: linear-gradient(180deg, rgba(255,255,255,.14), transparent 40%); }   /* top sheen */
```

Typical card anatomy:

```html
<div class="card">
  <div class="label">Metric name</div>
  <div class="big num">$12,345</div>
  <div class="sub num">from $10,000 · <span class="up">+23.4%</span></div>
</div>
```

Card header pattern: `.between` with a `.sym` (coin badge plus title) on the left and pills on the right.

### KPI card

`<div class="card kpi">` containing `.label`, `.value` (26px) and `.foot` (13px grey). Laid out in a `.grid.kpis` strip.

### Stats row

A 4-column mini grid inside a card, under a main number:

```css
.stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px 12px; margin-top: 16px; }
.stat .v { font-size: 16px; font-weight: 600; margin-top: 2px; letter-spacing: -.02em; }
```

Each `.stat` is a `.label` plus a `.v.num`.

### Key/value list

Rows with the label on the left (grey) and the value on the right, separated by hairlines:

```css
.kv { display: flex; justify-content: space-between; gap: 12px; padding: 9px 0; border-bottom: .5px solid var(--stroke); font-size: 13px; }
.kv:last-child { border-bottom: 0; }
.kv span:first-child { color: var(--text-2); }
.kv span:last-child { text-align: right; }
```

### Pills (badges)

```css
.pill { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 999px;
  font-size: 12px; font-weight: 500; background: var(--fill); color: var(--text-2); white-space: nowrap; }
.pill.green  { background: color-mix(in srgb, var(--green) 16%, transparent);  color: var(--green); }
.pill.red    { background: color-mix(in srgb, var(--red) 16%, transparent);    color: var(--red); }
.pill.orange { background: color-mix(in srgb, var(--orange) 18%, transparent); color: var(--orange); }
.pill.blue   { background: color-mix(in srgb, var(--blue) 16%, transparent);   color: var(--blue); }
.pill.gold   { background: color-mix(in srgb, var(--gold) 18%, transparent);   color: var(--gold); }
.pill.purple { background: color-mix(in srgb, var(--purple) 16%, transparent); color: var(--purple); }
```

The rule throughout: **tinted background at 16–18% plus full-strength text in the same colour.** `color-mix()` keeps it correct in both themes.

### Status dot

```css
.dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; display: inline-block; }
.dot.live { animation: pulse 2s ease-in-out infinite; }
@keyframes pulse { 0%,100% { opacity: 1 } 50% { opacity: .35 } }
```

It goes inside a pill: `<span class="pill green"><span class="dot live"></span>Open</span>`. Use a static dot for inactive states.

### Direction badge

`<span class="pill green">▲ Up</span>` / `<span class="pill red">▼ Down</span>`, used in table cells.

### Chips (filter / segmented selectors)

```css
.chips { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 16px; }
.chip { border: .5px solid var(--stroke); background: var(--glass); color: var(--text-2); border-radius: 999px; padding: 7px 14px;
  cursor: pointer; font: inherit; font-size: 13px; font-weight: 500; }
.chip.on { color: var(--text); background: var(--glass-strong); box-shadow: var(--shadow);
  border-color: color-mix(in srgb, var(--gold) 60%, transparent); }   /* gold outline when selected */
```

Two rows of chips are stacked: the first picks the data source, the second picks the period (months newest first, plus "All").

### Banners (page-level alerts)

```css
.banner { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; padding: 12px 16px; border-radius: 14px;
  font-size: 13px; font-weight: 500; border: .5px solid transparent; }
.banner.ok   { background: color-mix(in srgb, var(--green) 14%, var(--glass));  color: var(--green);  border-color: color-mix(in srgb, var(--green) 30%, transparent); }
.banner.warn { background: color-mix(in srgb, var(--orange) 14%, var(--glass)); color: var(--orange); border-color: color-mix(in srgb, var(--orange) 30%, transparent); }
.banner.bad  { background: color-mix(in srgb, var(--red) 14%, var(--glass));    color: var(--red);    border-color: color-mix(in srgb, var(--red) 30%, transparent); }
```

Copy pattern: `✓ All systems ready` / `! Ready, with 2 warnings` / `✕ 1 problem needs attention`, and `⚠ <message>` for alerts at the top of the Overview tab.

### Status check row (checklist)

A coloured 20px circle holding a glyph, then a bold name and a grey detail line.

```css
.check { display: grid; grid-template-columns: 22px 1fr; gap: 10px; align-items: start; padding: 11px 0; border-bottom: .5px solid var(--stroke); }
.check:last-child { border-bottom: 0; }
.check .ico { width: 20px; height: 20px; border-radius: 50%; display: grid; place-items: center; font-size: 11px; font-weight: 700; color: #fff; }
.ok .ico { background: var(--green); } .warn .ico { background: var(--orange); } .bad .ico { background: var(--red); } .na .ico { background: var(--text-3); }
.check .name { font-weight: 600; } .check .detail { color: var(--text-2); font-size: 12.5px; margin-top: 2px; }
```

```js
function check(state, name, detail) {
  const ico = { ok: "✓", warn: "!", bad: "✕", na: "–" }[state];
  return { state, html: `<div class="check ${state}"><div class="ico">${ico}</div><div><div class="name">${name}</div><div class="detail">${detail}</div></div></div>` };
}
```

### Tables

```css
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { font-weight: 500; color: var(--text-2); font-size: 12px; padding: 0 10px 10px; text-align: right; white-space: nowrap;
  position: sticky; top: 0; background: var(--glass-strong); }                 /* sticky header */
td { padding: 11px 10px; border-top: .5px solid var(--stroke); text-align: right; white-space: nowrap; }
th:nth-child(-n+3), td:nth-child(-n+3) { text-align: left; }                    /* first 3 cols left, numbers right */
td:first-child, th:first-child { padding-left: 4px; }
td.reason, th.reason { text-align: left; white-space: normal; min-width: 160px; } /* free-text column wraps */
tr:hover td { background: var(--fill); }
tr.open td { background: color-mix(in srgb, var(--blue) 6%, transparent); }     /* highlight "in progress" rows */
.table-wrap { overflow: auto; max-height: 70vh; }
.empty { color: var(--text-3); text-align: center; padding: 26px 0; font-size: 13px; }
.err { color: var(--red); font-size: 12px; }
```

Tables always sit inside `.card > .table-wrap`. Empty state: a single row with `colspan` and the `.empty` class, e.g. "No items in March 2026."

### Form controls

```css
select, input[type=text] { background: var(--glass); color: var(--text); border: .5px solid var(--stroke); border-radius: 10px; padding: 7px 10px; font: inherit; }
button.btn { background: var(--fill); color: var(--text); border: 0; border-radius: 10px; padding: 7px 12px; font: inherit; cursor: pointer; }
.logbar { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 12px; }
```

### Meter (horizontal progress bar)

```css
.meter { height: 8px; border-radius: 99px; background: var(--fill); overflow: hidden; margin-top: 8px; }
.meter > div { height: 100%; border-radius: 99px; transition: width .6s cubic-bezier(.2,.8,.2,1); }
```

```html
<div class="between"><span class="label">Progress to target · 64% of the way</span><span class="label num">at 1,234.00</span></div>
<div class="meter"><div style="width:64%;background:var(--blue)"></div></div>
```

The fill colour comes inline from status: blue by default, orange above about 75% (getting close), red for danger, green for good progress.

### Gold progress bar

```css
.progress { height: 8px; border-radius: 99px; background: var(--fill); overflow: hidden; margin: 10px 0 6px; }
.progress > div { height: 100%; background: linear-gradient(90deg, #c9a227, #ffd66b); border-radius: 99px; transition: width .6s; }
```

### Day tiles (calendar of daily verdicts)

```css
.days { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 12px; }
.day { width: 36px; height: 36px; border-radius: 11px; display: grid; place-items: center; font-size: 11px; font-weight: 600; background: var(--fill); color: var(--text-3); }
.day.PASS { background: color-mix(in srgb, var(--green) 20%, transparent); color: var(--green); }
.day.WARN { background: color-mix(in srgb, var(--orange) 20%, transparent); color: var(--orange); }
.day.FAIL { background: color-mix(in srgb, var(--red) 20%, transparent); color: var(--red); }
```

### Log viewer

The terminal is always dark, even in light mode, with colour-coded lines.

```css
pre.log { font-family: var(--mono); font-size: 12px; line-height: 1.5; background: #0b0b0d; color: #d1d1d6; border-radius: var(--radius); padding: 16px;
  height: 68vh; overflow: auto; margin: 0; white-space: pre-wrap; word-break: break-word; box-shadow: var(--shadow); }
pre.log .l-kill { color: #ff6961; font-weight: 700; }  /* critical */
pre.log .l-err  { color: #ff9f0a; }                    /* error / reject / fail */
pre.log .l-fill { color: #64d2ff; }                    /* key events (cyan) */
pre.log .l-ok   { color: #30d158; }                    /* success / started */
```

### Markdown panel

The docs tab renders a `.md` file with a tiny built-in parser (headings `#`–`###`, `- ` lists, `|` tables, `---` rules, `**bold**`, `` `code` ``, `[links](url)`).

```css
.md h1 { font-size: 22px; margin: 18px 0 8px; } .md h2 { font-size: 17px; margin: 20px 0 8px; } .md h3 { font-size: 14px; margin: 14px 0 6px; }
.md p, .md li { line-height: 1.6; } .md code { font-family: var(--mono); font-size: 12px; background: var(--fill); padding: 1px 5px; border-radius: 5px; }
.md table { margin: 8px 0 14px; } .md td, .md th { text-align: left; white-space: normal; position: static; }
.md hr { border: 0; border-top: .5px solid var(--stroke); margin: 16px 0; }
```

Always HTML-escape the source first, then apply the inline replacements.

---

## 8. Charts (pure inline SVG, no library)

All charts use `viewBox` with `preserveAspectRatio="none"` so they stretch to the card width, and `vector-effect="non-scaling-stroke"` so lines stay 2px wide whatever the stretch. Colours come from CSS variables, so charts follow the theme automatically.

### 8.1 Sparkline (area plus line)

A 600×110 viewBox at 100% width and 110px tall. The line is green if the series ended up, red if down. The area below fades from 28% opacity to 0.

```css
svg.spark { width: 100%; height: 110px; display: block; margin-top: 12px; }
```

```js
function spark(vals, up) {
  if (!vals || vals.length < 2) return `<div class="empty">no data</div>`;
  const W = 600, H = 110, lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const x = i => i / (vals.length - 1) * W, y = v => H - 4 - (v - lo) / span * (H - 10);
  const line = vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  const col = up ? "var(--green)" : "var(--red)", id = "g" + Math.random().toString(36).slice(2, 8);
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <defs><linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${col}" stop-opacity=".28"/><stop offset="1" stop-color="${col}" stop-opacity="0"/></linearGradient></defs>
    <path d="${line}L${W} ${H}L0 ${H}Z" fill="url(#${id})"/>
    <path d="${line}" fill="none" stroke="${col}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`;
}
```

There are no axes, gridlines or tooltips; context comes from the stats row underneath (current, high, low, change).

### 8.2 Ring gauge (donut)

92×92px, placed at the right of a card next to a big number. It shows a fraction from 0 to 1 with a text label in the middle.

```css
.ring { width: 92px; height: 92px; flex: none; }
.ring text { font-family: var(--sans); font-weight: 600; fill: var(--text); }
```

```js
function ring(frac, color, label) {
  const r = 40, c = 2 * Math.PI * r, v = Math.max(0, Math.min(1, frac));
  return `<circle cx="50" cy="50" r="${r}" fill="none" stroke="var(--fill)" stroke-width="10"/>
    ${v > 0 ? `<circle cx="50" cy="50" r="${r}" fill="none" stroke="${color}" stroke-width="10" stroke-linecap="round"
      stroke-dasharray="${c * v} ${c}" transform="rotate(-90 50 50)" style="transition:stroke-dasharray .6s"/>` : ""}
    <text x="50" y="56" text-anchor="middle" font-size="18">${label}</text>`;
}
// <svg class="ring" viewBox="0 0 100 100">${ring(0.62, "var(--green)", "62%")}</svg>
```

Colour by threshold: blue when normal, orange when getting high, red when critical (for a "usage" gauge), or green at 50% and above and orange below (for a "success rate" gauge). It starts at 12 o'clock and fills clockwise with round caps.

### 8.3 Diverging bar chart (positive/negative per item)

A 600×90 viewBox at 100% width and 90px tall. There is a centre baseline: green bars go up and red bars go down, scaled to the largest absolute value. Bars keep a minimum width so a few items don't turn into fat blocks (`W / max(n, 12)`).

```js
function bars(vals) {
  if (!vals.length) return `<div class="empty">no data yet</div>`;
  const W = 600, H = 90, m = Math.max(...vals.map(Math.abs)) || 1, bw = W / Math.max(vals.length, 12);
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" style="width:100%;height:90px;display:block;margin-top:14px">
    <line x1="0" x2="${W}" y1="${H / 2}" y2="${H / 2}" stroke="var(--stroke)"/>
    ${vals.map((p, i) => { const h = Math.abs(p) / m * (H / 2 - 4); return `<rect x="${i * bw + 1}" width="${Math.max(1, bw - 2)}" rx="1.5"
      y="${p >= 0 ? H / 2 - h : H / 2}" height="${Math.max(1, h)}" fill="${p >= 0 ? "var(--green)" : "var(--red)"}" opacity=".85"/>`; }).join("")}</svg>`;
}
```

### 8.4 Performance card layout (how the charts combine)

```
┌───────────────────────────────────────────────┐
│ Net total                            ╭──────╮ │
│ +$1,234.56   (26px, green/red)       │ 62%  │ │  ← ring = success rate
│ 24 items · avg + $80 · avg − $40     ╰──────╯ │
│ ───────────────────────────────────────────── │
│ Ratio      Best       Worst      Count        │  ← .stats (4 columns)
│ 1.85       +$420      −$210      15 / 24      │
│ ▮ ▮▁ ▮ ▁▮ ▮▁ ▮ ▮ ▁▮  ▮                        │  ← diverging bars, one per item, in time order
│ Category A ........................ 12 · +$900│  ← .kv breakdown rows
│ Category B ........................ 12 · −$100│
└───────────────────────────────────────────────┘
```

Rules: big numbers are coloured with `.up`/`.down` according to sign; "best" is always green and "worst" always red; counts show as `wins / total`.

---

## 9. Formatting helpers

```js
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money  = (x, d = 2) => x == null ? "" : (x < 0 ? "−$" : "$") + Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const signed = (x, d = 2) => x == null ? "" : (x > 0 ? "+" : x < 0 ? "−" : "") + "$" + Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (x, d = 2) => x == null ? "" : (x > 0 ? "+" : "") + (x * 100).toFixed(d) + "%";
const n   = (x, d = 2) => x == null || Number.isNaN(+x) ? "—" : Number(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const cls = x => x > 0 ? "up" : x < 0 ? "down" : "";             /* colour class by sign */
const when = t => t ? new Date(t * 1000).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
const ago = s => s == null ? "—" : s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${(s / 3600).toFixed(1)} h ago`;
const dur = s => s == null ? "" : s < 3600 ? `${Math.round(s / 60)} min` : s < 86400 * 2 ? `${(s / 3600).toFixed(1)} h` : `${(s / 86400).toFixed(1)} d`;
```

Conventions:

- Money is shown as `$12,345.67`; signed values as `+$12.34` / `−$12.34` with a real minus sign (U+2212).
- Headline balances use 0 decimals; P&L-style deltas use 2.
- Percentages carry an explicit `+`.
- Missing values show `—`, never `0` or `NaN`.
- Times use the `23 Nov, 17:48` format. Relative times read "42 s ago", "5 min ago", "2.3 h ago". Durations read "35 min", "4.2 h", "3.1 d".
- A sub-line joins facts with ` · `.
- Always `esc()` any text that comes from data before putting it in HTML.

---

## 10. Tabs (pages)

Each tab is a `<section class="page" id="p-NAME">`; the one shown has `.on`. Every page starts with `h1` plus `p.sub` (one sentence saying what the page shows and where the data comes from).

```css
.page { display: none; } .page.on { display: block; animation: fade .35s ease; }
@keyframes fade { from { opacity: .3; transform: translateY(4px); } to { opacity: 1; transform: none; } }
.fade { animation: fade .5s ease; }   /* also applied to cards that re-render */
```

```js
document.querySelectorAll(".tab").forEach(b => b.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("on", x === b));
  document.querySelectorAll(".page").forEach(p => p.classList.toggle("on", p.id === "p-" + b.dataset.tab));
  location.hash = b.dataset.tab;                 /* deep-linkable: /#history */
  /* lazy-load heavy tabs here (logs, docs) */
});
const initial = location.hash.slice(1); if (initial) document.querySelector(`.tab[data-tab="${initial}"]`)?.click();
```

### Tab 1: Overview (the home screen)

Top to bottom:

1. **Alert banners** (`.banner.bad`, prefixed with `⚠`), shown only when something is wrong.
2. **Hero row** (`.g-hero`, 5 cards):
   - A wide first card with a 40px `.big` headline number and a sub-line (`from $X · +Y% · …`).
   - Three KPI cards, each a `.mid` number coloured by sign plus a sub-line with its breakdown (e.g. "today", "since start", "in progress").
   - A gauge card: number on the left, ring gauge on the right (`.between`).
3. **Live item section** (`.g-2`):
   - Left: a "ticker" card with a coin badge, name, faint code, and an Open/Closed pill (green with a pulsing dot when live). Below it, a 40px current value next to a ▲/▼ change pill and a faint "today" label, then a **sparkline**, then a 4-column stats row.
   - Right: a detail card for the current active item. It shows a big coloured ▲/▼ state plus its size, a "since / held for" sub-line, a value-with-percent block, a 4-column stats row, and two **meters** (distance to a limit; progress to a target).
4. **Per-source cards** (`.g-eq3`): one card per data source or worker, each with the same structure, or an `.empty` "not running" state.
5. **Worker/process cards** (`.g-2`): for each, a header with a mode pill and a health pill (green "42 s ago" with a live dot, or red "Stale 5 min ago"), then two big side-by-side values, two meters, a `.kv` list of details, and a sync pill at the bottom (`✓ In sync` or `⚠ A vs B`).
6. **Performance plus Schedule** (`.g-3`, 2:1):
   - Performance card: see 8.4.
   - Schedule card: the current local time of the reference timezone, a `.mid` state line ("Session open" / "Break" / "Weekend"), a countdown sub-line ("resumes in 3.2 h"), and `.kv` rows for the schedule windows plus each worker's alive/stale/offline status.
7. **Last actions**: a `.kv` list of the latest 8 events (timestamp on the left, description on the right), or the empty state "No recent events."

### Tab 2: History

- `h1` plus a `p.sub` that explains how items are grouped by period and which timezone is used.
- Chip row 1: data source selector.
- Chip row 2: period selector (`November 2026`, `October 2026`, …, `All since <start>`), newest first, current period selected by default.
- KPI strip (`.kpis`, 5 cards): net total, in-progress value, success rate, category A total, category B total, each with a `.foot` count.
- Full table in a card: Opened · Direction badge · Closed (or a blue `open` pill) · Size · Start value · End value · Duration · Result (coloured) · % (coloured) · free-text "How it ended" (`.reason`, wraps, muted). Newest first; in-progress rows are tinted blue (`tr.open`).

### Tab 3: System Readiness

- A summary banner at the top: green `✓ All systems ready`, orange `! Ready, with N warnings` or red `✕ N problems need attention`.
- The same count is mirrored as a badge pill on the sidebar tab (red number, orange number, or green ✓).
- A 2-column grid of cards, each a checklist of `.check` rows grouped by theme: processes, external connections, limits/thresholds, setup/credentials ("set", never showing values), and version/notifications.
- Each check is `ok`, `warn`, `bad` or `na`, with a one-line human detail ("pid 1234 · last update 42 s ago").

### Tab 4: Logs

- Toolbar (`.logbar`): a process `<select>`, a free-text filter input ("Filter (e.g. error, started)"), a line-count select (200 / 400 / 1000), a "follow" checkbox (auto-scroll to the bottom), and a Pause/Resume button.
- A dark `pre.log` terminal, 68vh tall, with colour-coded lines (critical red-bold, error orange, key event cyan, success green).
- Polls every 5s only while the tab is visible. The server masks IDs and tokens before sending.

### Tab 5: Account

- KPI strip (4 cards): total value, used vs available, a usage level in % (with a foot note about the danger threshold), and a lifetime cost/fees number coloured by sign.
- Two side-by-side table cards: "Open items" (opened, direction badge, owner, size, value, limit — a missing limit shows a red "none" — and allocation) and "Pending orders/tasks" (type, reference `#id`, value).

### Tab 6: Docs

- `p.sub` with an external link (`Open the … page ↗`).
- Two `.kv` cards side by side: a "settings at a glance" list, and a "reference figures" list.
- A full-width `.card.md` that lazy-loads and renders a markdown file the first time the tab opens ("loading…" placeholder, red `.err` on failure).

---

## 11. Data flow and refresh

- **Server:** a tiny localhost-only HTTP server (Python `http.server`, bound to `127.0.0.1`) serves the static HTML and JSON endpoints. Static paths are resolved and confined to the dashboard and docs folders (no path traversal). JSON and HTML responses send `Cache-Control: no-store`.
- **Endpoints pattern:** one JSON per concern, e.g. `/broker.json` (external source snapshot), `/combined.json` (latest records per worker), `/history.json`, `/status.json` (readiness), `/logs.json?name=&n=` (whitelisted names, redacted). Errors return `{"error": "..."}` with 500/502.
- **Client state:** one global object `S` holding the last response of each endpoint plus UI selections (selected source, selected period).
- **Polling:**
  - Fast loop every **5s**: external snapshot plus latest records, then re-render Overview, Account and Readiness, and update the sidebar sync pill.
  - Slow loop every **15s**: history plus status, then re-render History, Readiness and Overview.
  - Clock every **1s**: sidebar clock and session pill.
  - Logs every **5s**, only when the Logs tab is open and not paused.
- **Fetch:** `fetch(url, { cache: "no-store" })`; a non-OK response throws `"<url>: HTTP <status>"`. A failure in one feed never blanks the page: it turns the sync pill red ("unreachable") and adds an alert banner, and the other cards keep their last data.
- **Rendering:** each section has a `renderX()` that rebuilds its `innerHTML` from template strings. It is simple and fast enough at this scale.

---

## 12. Theme toggle

```js
const root = document.documentElement;
root.dataset.theme = localStorage.getItem("app-theme") || "";      /* "" = follow OS */
$("theme").onclick = () => {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  root.dataset.theme = dark ? "light" : "dark";
  localStorage.setItem("app-theme", root.dataset.theme);
};
```

---

## 13. Copy and voice

- Sentence case everywhere ("System readiness", not "System Readiness" in headings inside pages; sidebar labels may be title case).
- Labels are short nouns ("Win rate", "Spread", "Last event"). Sub-lines are fact chains joined with ` · `.
- Empty states are quiet and specific: "No items in March 2026.", "not running", "no data yet".
- Status copy is plain: "Open" / "Closed", "alive" / "stale" / "offline", "✓ In sync".
- Never show secrets; say "set (values never shown)".

---

## 14. Checklist to reproduce the look

1. Paste the tokens (section 2) and the body background.
2. Build the sidebar plus main grid (section 4) and the tab switcher (section 10).
3. Use only `.card`, `.label`, `.big`/`.mid`, `.sub`, `.stats`, `.kv`, `.pill` and `.meter` for content. Resist adding new primitives.
4. Inline SVG Feather-style icons at 17px, `stroke-width: 2`, `currentColor`; gold when active.
5. Charts: sparkline, ring and diverging bars from section 8, coloured only with CSS variables.
6. Tabular numbers, a real minus sign, `—` for missing values, `·` separators.
7. Test both themes, and widths of 1320, 1100, 900 and 820px.
