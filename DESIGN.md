---
name: Argus
description: Hand-inked lettering with a hundred eyes, and eleven colourful bugs for it to catch.
colors:
  ink: "#17151f"
  paper: "#ffffff"
  soft: "#55516a"
  coral: "#ff5b45"
  sun: "#ffc42e"
  jade: "#12b886"
  leaf: "#8fd14f"
  blue: "#3d8bff"
  sky: "#a9dcff"
  pink: "#ff86c8"
  plum: "#9b6bff"
  fail: "#c9301c"
  pass: "#08754f"
typography:
  display: { fontFamily: Gasoek One, fontWeight: 400, lineHeight: 1 }
  book: { fontFamily: Lora, fontWeight: 400, lineHeight: 1.5 }
  body: { fontFamily: Gabarito, fontWeight: 400, lineHeight: 1.55 }
---

# Design

The word ARGUS is the giant from the myth. Its letters are black ink with a fine dot texture, they have legs, and exactly one hundred eyes look out of them. The white cow he guarded sleeps beside him, and the peacock that inherited his eyes stands on top.

## Rules

- **Ink on paper.** Drawings are black and white with lines that swell and thin. Shade with dots, not grey.
- **Colour belongs to the bugs and the peacock.** Each of the eleven page checks has its own bug, and the drawing shows the fault: the caterpillar is too wide, the worm is cut off, the one in the ice is a frozen menu. Use a bug only for its own check. In the dashboard one may also stand for a demo store with a similar fault. While a test runs, bugs also walk along the edges of boxes or fly across, and at other times one walks along the bug jar now and then. They appear nowhere else, because they would annoy people who are working. Those only play. They can be squashed, which nothing mentions, they never block a control, and they stay away with reduced motion. A bug that sits on a page in the map is a fault that was found there.
- **In results, colour means an outcome.** Coral failed, jade passed, yellow is unsure. A word or shape always says the same.
- **Eyes mean checks.** One open eye or feather is one finished check, and a shut eye has not run yet. Do not use rows of eyes as decoration.
- **Light ground.** Website sections run from one pale tint into the next. The dashboard and report also have a dark version.

## Type

Gasoek One is for headings and verdicts only. On the website one letter o in each heading is an eye, and it stays a real letter. Lora carries the opening line and the lead under a heading. Gabarito is for everything else. The report uses the system font for its text, so the file stays small.

## Shapes

Boxes have a 2.5px ink outline and slightly uneven corners. Buttons are pills that turn yellow under the pointer. No drop shadows.

## Motion

Motion shows what Argus does: eyes follow a bug, a check scans a page, a second try lands beside the first. Nothing on a page blocks reading while it moves. With reduced motion everything appears in its finished state.

## The workspace

The workspace is a quiet tool. It uses Gabarito at fixed sizes, hairline borders and white panels on a dotted ground. Colour there means a result, except yellow for starting a test and blue for a test that is running. The map is the centre: pages hang from the page that led to them, every second column sits lower so lines pass between pages, a dot marks each press, and a finished test leaves its route in the colour of its result. The home page is where the drawings live. Its cover has the cow, the peacock or both on a colour the owner picks, with the workspace name in Gasoek One, and the peacock's eyes follow the pointer. Steps are eyes that open when something is really done. The bug jar shows the eleven bugs, in colour once Argus has found that fault on one of the owner's websites and as a grey shape before. Actions on a website are in its three-dot menu, the account is in Settings, and deleting always asks once more.

## Where it lives

The website's drawings are in apps/site/art and its styles in apps/site/style.css. The workspace adds apps/site/app.css and its map is apps/site/map.js. The dashboard's styles are in apps/web/app/globals.css, and the report's are in html_report.py.
