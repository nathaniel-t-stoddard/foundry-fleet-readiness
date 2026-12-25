# Design

An operations tool for readiness analysts, maintenance planners and commanders who look at it all
day. It is designed to be read at a glance, to show status unambiguously, and to look like
equipment rather than a marketing site.

## Principles

- **Status is the interface.** The four readiness codes each get one color, used the same way
  everywhere: chips, the fleet strip, map markers and the score waterfall. Nothing else uses them.
- **Numbers first, then why.** Each screen leads with the figure that answers the user's question
  (mission-capable rate, assets down, transfers that restore readiness), then shows the evidence.
- **Every change goes through a reviewed form.** Actions open a form built from the Ontology's
  Action metadata, with submission criteria checked live. The copilot fills the same form; it never applies.
- **Quiet chrome.** A dark 84 px rail and a light working surface. Borders and spacing separate
  panels; there are no shadows or gradients.

## Color

| Token                | Hex                   | Role                                                                                             |
| -------------------- | --------------------- | ------------------------------------------------------------------------------------------------ |
| `plate`              | `#e9ece8`             | App background (instrument-panel grey-green)                                                     |
| `panel`              | `#f7f8f6`             | Panels and tables                                                                                |
| `ink` / `ink-2`      | `#18211e` / `#34403b` | Text, the nav rail                                                                               |
| `muted`              | `#5b6661`             | Secondary text (5.6:1 on `panel`, 5.0:1 on `plate`)                                              |
| `rule` / `rule-soft` | `#c5cbc6` / `#dde1dd` | Borders, table rules                                                                             |
| `fmc`                | `#2e6b3f`             | Fully mission capable                                                                            |
| `pmc` / `pmc-ink`    | `#b07a12` / `#7d560f` | Partially mission capable (fills / text: the fill amber is only 3.1:1 as text, the ink is 5.5:1) |
| `pmc-on`             | `#0d1210`             | Labels on the PMC fill (5.1:1; white is 3.7:1 and `ink` 4.4:1). Other fills take white labels    |
| `nmcm`               | `#b23a22`             | Not mission capable: maintenance                                                                 |
| `nmcs`               | `#4a3f99`             | Not mission capable: supply                                                                      |
| `focus`              | `#1d5fbf`             | Keyboard focus ring                                                                              |

Each status has a pale wash for backgrounds. NMCS is violet rather than a second red, so
"waiting on parts" and "in maintenance" stay distinct for people with red-green color deficiency.
Status is never conveyed by color alone: chips carry the code and bars have text labels.

## Type

- **Barlow Condensed** for headings, big figures and table headers. It is narrow, so it fits dense
  numbers, and it reads like stenciled equipment labels.
- **Barlow** for body text and controls.
- Tabular figures (`.num`) wherever numbers line up in columns.

## Layout

```
+----+------------------------------------------------------------+
|    | Fleet strip: MC 81%  [=====FMC=====|PMC|NMCM|NMCS]  persona |
| N  +------------------------------------------------------------+
| a  | Page header and primary actions                            |
| v  | +---------------------------+ +--------------------------+ |
|    | | Main panel (map, table)   | | Supporting panel         | |
| r  | +---------------------------+ +--------------------------+ |
| a  |                                                            |
| i  |                                     Copilot drawer (right) |
| l  |                                                            |
+----+------------------------------------------------------------+
```

- The fleet strip is always visible, so every page keeps the fleet-level answer in view.
- Two-column grids collapse to one column below the `lg` breakpoint. Tables scroll horizontally
  instead of wrapping IDs.
- Map labels are HTML overlays positioned over the SVG and spread apart by collision avoidance, so
  they stay legible at any width.

## Accessibility

- Visible focus on every interactive element. The nav rail, persona switcher, dialogs and drawer
  are keyboard operable (Radix primitives).
- Charts carry text equivalents: the status bar has an `aria-label`, and the score waterfall has a
  screen-reader summary.
- Motion is limited to transitions on the fleet strip and drawer, and turned off under
  `prefers-reduced-motion`.
