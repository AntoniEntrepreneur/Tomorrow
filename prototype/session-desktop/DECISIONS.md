# Session desktop layout: decisions (issue #175)

**Status:** decided 2026-12-26 · **Winner:** C, Centre rail, with the add/edit form from A

Builds on `prototype/construction-page/DECISIONS.md`, and replaces its single row of stamps and its fixed bottom tray on wide screens. Production changes to the Session page are separate work.

## Layout

Three columns, each filling the window height. The rail scrolls on its own, so the side columns stay put.

| Column | Holds |
|---|---|
| Left: must be resolved | Date, weather, + Flex with unplaced Flex, + Draft with Drafts |
| Centre: the day | + Anchor, From Library, then the rail from wake to sleep |
| Right: finish | Submit, Undo, Redo, Reset, the add/edit form, blockers, + To-do with To-dos |

## The questions in the ticket

| Question | Decision |
|---|---|
| Does a typical day fit at 1440x900? | Yes, without scrolling. A busy day scrolls |
| How do Gaps scale? | By time, at least 45px an hour. Gaps under about 25 minutes stop shrinking so the label stays readable |
| How thick are blocks? | Rows are at least 44px (41px drawn). Longer items grow with time |
| Three areas or one list? | Three areas, split by whether they block Submit |
| Submit, Undo, Redo, Reset | Top of the right column |
| Date and weather | Top of the left column |
| From Library | Beside + Anchor, above the rail |
| Blockers after a blocked Submit | A list under Submit; each entry jumps to its item. The items are marked too. Nothing is red before that |
| Add and edit form | In the right column, so the day stays visible |
| When does it become one column? | Below 1080px |

## Reasons

- The owner preferred C over A (rail left, work column right) and B (top bar with one list).
- The first version of C fitted every day on screen, but its blocks were too thin. Squeezing Gaps instead made a 15m and a 1h Gap look alike. The owner chose thicker blocks and Gaps in proportion, and accepts scrolling.
- A dialog covered the day while adding or editing, so the form moved into the right column.

## Accepted trade-offs

- Short items are drawn taller than their real length: a 15m and a 45m item look the same.
- The page is not used on a phone, so no phone layout was designed. Below 1080px, which includes a 1440px Mac window at 200% zoom, unplaced Flex and Drafts fold above the rail.

## Reference

`python3 prototype/session-desktop/serve.py`, then `?variant=C`. A and B are kept for comparison only.
