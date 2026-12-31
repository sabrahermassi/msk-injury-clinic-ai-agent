---
name: MSK Query AI
description: A calm, sage and forest-green workspace for clinical records.
colors:
  bg: "#f2f5f2"
  card: "#ffffff"
  raised: "#ffffff"
  text: "#142922"
  muted: "#69706a"
  border: "#e0e7e1"
  input: "#d3d8d4"
  accent: "#21382b"
  on-accent: "#f4f7f1"
  sage: "#e2ece4"
  sage-text: "#3b5c4a"
  chart: "#7a8f72"
  error: "#a5453f"
  success: "#3b7a4a"
  pain-low-bg: "#dcefe0"
  pain-low: "#24593a"
  pain-mid-bg: "#f7ead0"
  pain-mid: "#7a5200"
  pain-mid-dot: "#b7801a"
  pain-high-bg: "#f6ded8"
  pain-high: "#93352c"
  mark: "#f2dd8f"
  on-mark: "#142922"
typography:
  display:
    fontFamily: "Newsreader, ui-serif, Georgia, serif"
    fontSize: "2.125rem"
    fontWeight: 500
    lineHeight: 1.1
    letterSpacing: "-0.015em"
  section:
    fontFamily: "Newsreader, ui-serif, Georgia, serif"
    fontSize: "1.625rem"
  card:
    fontFamily: "Newsreader, ui-serif, Georgia, serif"
    fontSize: "1.25rem"
    fontWeight: 600
  read:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.0625rem"
    lineHeight: 1.65
  body:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1rem"
    lineHeight: 1.6
  secondary:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
  small:
    fontFamily: "Figtree, ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.8125rem"
rounded:
  tag: "6px"
  control: "8px"
  card: "12px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    rounded: "{rounded.control}"
    padding: "0 18px"
    height: "40px"
  button-secondary:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
  button-secondary-hover:
    backgroundColor: "{colors.sage}"
  field:
    backgroundColor: "{colors.raised}"
    rounded: "{rounded.control}"
    padding: "9px 12px"
  card:
    backgroundColor: "{colors.card}"
    rounded: "{rounded.card}"
    padding: "20px 22px"
  tag:
    backgroundColor: "{colors.sage}"
    textColor: "{colors.sage-text}"
    rounded: "{rounded.tag}"
    padding: "4px 10px"
---

# Design System: MSK Query AI

## Overview

**Creative North Star: "The Calm Record"**

A quiet, calm tool: a soft sage page, white cards, dark forest green for the one thing to press, and serif headings. It is a tool first, so reading and finding beat decoration. Light theme only.

**Key Characteristics:**
- Calm, roomy, one main button per task
- Colour carries meaning: pain level, helped, did not help
- Flat surfaces with hairline borders
- Leaf art and the italic warm line are the only ornament

## Colors

Muted greens on a pale sage page, with colour kept for meaning.

- **Forest** (`accent`): the main button, focus outlines and strong text marks.
- **Sage** (`sage`, `sage-text`): the current page in the menu, tags and soft hover.
- **Mist and white** (`bg`, `card`, `raised`): the page, then cards and fields.
- **Ink and grey** (`text`, `muted`, `border`, `input`): text, hints, hairlines and field outlines.
- **Pain levels** (`pain-low`, `pain-mid`, `pain-high` and their backgrounds): pain level tags and chart dots.
- **State** (`error`, `success`, `mark`): failures, what worked and a highlighted quote.

**The Pain Colour Rule.** Green is pain 1 to 3, amber 4 to 6, red 7 to 10. Always show the number too.

## Typography

Newsreader serif for headings, Figtree for everything read or pressed. The sizes are in the variables above.

**The Warm Line Rule.** Crimson Text italic is for encouraging lines only, never for forms or instructions.

## Layout

- A 256px sidebar beside the page; the page is at most 1200px wide. With a patient picked, the icon menu replaces the sidebar and the page takes the full width.
- A main column with a 365px side column, which drops below at 1100px.
- Log in, the invite and the new password are two equal halves: what the app does on sage with the leaf art, then the form in a card. The left half's pieces rise one after another; the form is there at once. At 760px only the form shows.
- Ask fills the window after the first question: the chat, what is being read (only when there is something; its × closes it until you press a source) and a 360px agent history, each scrolling on its own.
- A picked patient: the menu shows the clinician under the app's mark. It is a `--width-rail` strip of icons with their words under them on every patient screen, and an arrow on its edge puts it away and brings it back. The patient bar is a teal band: initials, the picker and the details, larger on Patient files.
- A picked patient also changes the look: near-black text, white, a rich teal (`#0b6b62`) for buttons and the current page, a very light teal for question cards, tags and name circles, 4px and 6px corners, DM Sans throughout. The mark is a filled heart with a pulse line, with the app's name beside it. Your notes pages keep the colours and fonts above.
- Ask about a patient has two columns from the start: the chat, with the agent's steps in it, and the patient's records. The records are every PDF page in one scroll, newest document date first, with the quoted words on `--mark`. Both columns start alike: a title (`Ask about <name>`, with the `AI agent` tag at its top right, and `Patient records`), then a drop-down (quick questions, and the document with bigger and `⋮` for Download and Open PDF), and the page number, zoom and small pages float over the bottom of the pages. Once a question is asked, the `Ask about <name>` title and its tag leave the screen. A picked patient opens on Ask, the finished answer shows above the steps, and below 1101px a button jumps to the quoted page.
- Patient files is the saved PDFs as a table, named without their date and `.pdf`, joined to the patient band above as one sheet, which also shows the longest PDF. Its top row has the title, the count, a Year drop-down and "Add PDFs". Body regions are small tags, the first three and "+N". A row's `⋮` opens what was read from it, and View opens the PDF window on the right (over the whole screen below 1101px). "Add PDFs" opens the drop area under that row, where chosen PDFs wait for Start upload and each upload's result shows.
- The patient screens use the Phosphor icons in `clinic/ClinicIcon.tsx`; your notes pages keep their own.
- The static demo starts on the log-in page in the clinic colours, without the leaves, its fields filled in and locked. - At 760px the sidebar becomes a menu and rows stack.
- Spacing is 8, 12, 16 or 24px: 8 inside a pair, 16 between boxes, 24 around a panel's edge and between sections.
- The page's own padding is `--page-top`, `--page-side` and `--page-bottom`, smaller on a phone.
- A field or drop-down is 44px high, with a small label above it, never inside it, and the same outline everywhere.
- An open drop-down list is the app's own: a card with a soft shadow, the chosen row on `--sage` with a tick, a lighter one under the pointer. A browser without customizable selects shows its own list.
- A pain level is always the slider, and its far left means none. Buttons in a form are 44px, the main one first.
- The Search and Ask boxes are soft: rounded 20px, a pale edge, a light shadow, and an arrow that stays pale until there is something to send. On the patient screens the arrow is always solid teal.
- Outlines are pale by the owner's choice, below WCAG 2.2's 3:1 for a field's edge. A field being typed in darkens its edge; buttons keep a ring for the keyboard.
- Every area that scrolls has the same thin bar, and a column at its end does not move the page. The browser's own bounce stays. Every page opens at its top.
- Boxes in a row are equal columns, and a slider is one column wide.
- The main search box is the one exception to the height: 60px, so it stands above its filters.

## Elevation & Depth

**The Flat Rule.** No drop shadows, except a soft one under the Search and Ask boxes, an open drop-down list, and what floats over the PDF pages (the page tools and their `⋮` menu). The clinic pages are the exception: their white boxes sit on a grey page (`--bg`) with a light shadow (`--shadow-card`), and the patient bar is a teal band (`--band`) with the facts spread evenly across it, no boxes, a small label over a big value. Depth comes from a white card on the sage page and a hairline border.

## Shapes

Gently rounded: 12px cards and lists, 8px buttons and fields, 6px tags.

## Components

- **Buttons:** solid forest for the one main action of a task, white with an outline for the others; they shrink slightly when pressed.
- **Button size:** main and other buttons are the same size and shape: 40px high (`--height-button`), 44px on a phone (`--height-tap`). Only colour sets them apart.
- **Ready-made question:** pale sage, one a line, left, above the ask box; 32px high (`--height-chip`), 44px on a phone. Below 720px of window height the list shows about three and scrolls. With a patient picked they are a full-width list under `Quick questions`; after the first one they are the app's drop-down. The demo opens on one centred column: an `AI agent` tag with a star and fully round ends (`--radius-pill`), the patient's name, and the questions as cards with an icon (in a `--size-card-icon` box) and a short name, a little rounder than the other boxes (`--radius-ask`), with a `Patient files` card last. A question the records can't answer says so on its card. The demo shows the ask box switched off, its arrow turning into Stop while it answers; the pages searched and left out are folded away. Each answer has its sources under it, each with the document, date and page. The area around a PDF page is white.
- **Switch:** choosing between two views is not a button; the pale sage flows to the chosen side.
- **Delete:** red outline, and it asks first. On Patient files the button is plain, and red shows only in the confirm step.
- **Fields:** white, outlined, 8px corners.
- **Cards:** white, hairline border, 12px corners, no shadow.
- **Tags:** small and soft; pain level tags use the pain colours.
- **Menu:** the current page has a sage background and bold text; on the patient screens it is solid teal with white text.
- **Motion:** pages and opened parts rise into place (every page inside `.page`), a patient's screens morph from one layout to the next (`slide.ts`: the records bigger, zoom, small pages; `--time-glide`, quicker than the rest). Whole screens never cross-fade: two on top of each other read as a fault, and the room for what opens in place grows and shrinks (`Fold.tsx`), in one slide: its content is there before it opens and only fades; hover colours ease in.

## Do's and Don'ts

### Do:
- Do take every colour, size and radius from the variables in web/src/index.css.
- Do keep text at 13px or larger and touch targets at 44px on a phone.
- Do meet WCAG 2.2 AA, except the pale field and button outlines the owner chose, and keep the focus ring on buttons.
- Do respect reduced motion.

### Don't:
- Don't write a new colour or size into a component.
- Don't use a coloured stripe on the side of a card.
- Don't add a second solid green button to one task.
- Don't show a control with nothing behind it.
