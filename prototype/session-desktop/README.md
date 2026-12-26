# PROTOTYPE: desktop layout for the Session page

**Throwaway.** Answers [#175](https://github.com/AntoniEntrepreneur/Tomorrow/issues/175): how should the Session page use a Mac-sized screen, so the whole wake-to-sleep day is visible while you build it?

**Status:** decided. **C, Centre rail**, revised. See [`DECISIONS.md`](DECISIONS.md).

## Run

```bash
python3 prototype/session-desktop/serve.py
```

Opens `http://127.0.0.1:8770/index.html?variant=A&day=busy`. The bottom bar (or the left and right arrow keys) switches variant; it also switches day and screen size, and says how much of the day is visible. All data is made up and held in memory. It is a separate page, not `?variant=` on the real Session page, because that page loads the real Session.

## Variants

| | A: Split desk | B: Top bar + one list | C: Centre rail |
|---|---|---|---|
| Layout | Rail left, work column right (the ticket's starting direction) | Full-width bar, list left, rail right | Three columns with the rail in the middle |
| Not on the rail | Three areas: Flex, Drafts, To-dos | One typed list | Left: blocks Submit. Right: never blocks |
| Stamps | Row at the top of the work column | In the top bar | Each sits where its item lands |
| From Library | Full-width button under the stamps | Fifth stamp | Beside + Anchor, above the rail |
| Submit | Foot of the work column | Top right, with a "14 left" count | Top of the right column |
| Undo, Redo, Reset | Beside the date | Beside Submit | Under Submit |
| Blockers after Submit | List above Submit | Marked on each row, no separate list | List under Submit |
| Add and edit form | In the work column, day stays visible | Dialog | In the right column, day stays visible |
| Gap height | By time | Time past 45m is squeezed, so blocks get more room | By time, at least 45px an hour; blocks at least 44px; hour ruler |
| One column below | 860px: bottom tabs open a drawer that shrinks the rail | 860px: "The day" and "Not on the rail" tabs | 1080px: one scrolling page with folded sections |

In all three, the rail fits its height: rows are sized by time but never below one readable line. If the lines alone do not fit, the rail scrolls. Overlapping Anchors sit side by side. Red appears only after a blocked Submit.

Not included: Day Template editing, Checklist editing, weather loading, and duration suggestions.
