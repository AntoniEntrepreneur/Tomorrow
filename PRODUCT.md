# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

One person: the owner, who is also the developer. It is a private, unpublished, single-user tool, and there is no secondary audience.

They use it the night before, at their Mac, to work out what tomorrow will hold. The next day they read and tick off the finished Plan on the same Mac. Phone use is secondary.

They are an expert in the product's vocabulary, so the construction page needs no onboarding or explanation of its terms.

## Product Purpose

Tomorrow is a personal next-day planner: the night before, it produces a believable wake-to-sleep Plan for the coming day.

Success, as confirmed by the owner:

- **Believable Plan:** everything fits between wake and sleep, with nothing overcommitted or left vague.
- **Nothing forgotten:** calendar items, reminders, to-dos and things to pack are all captured.

When these conflict with speed of completion, these win.

## Positioning

A Plan cannot be finished dishonestly. Submit is blocked while any Draft is unresolved, any Flex is unplaced, or another finalization blocker remains. Whatever does not fit must be placed, changed or explicitly Dropped.

## Operating Context

- **Start:** the `tomorrow` command opens tonight's Session in the browser, served from the local machine.
- **Construct:** resolve imported and typed items, place Flex into Gaps, attach Checklists, then Submit.
- **Use:** Submit writes a standalone HTML Plan to the Desktop. `tomorrow plan` reopens the newest one that is not in the past.
- **Maintain:** `tomorrow library` opens the Day Template, Activity Template and Checklist library. `tomorrow defaults` shows or changes usual wake and sleep times.
- **Inputs:** Apple Calendar and Reminders through EventKit, weather for a saved location, and the owner's reusable library.

A Plan is a one-shot artifact for its day. Mid-day reshuffling is out of scope, and past Plans are discarded.

## Capabilities and Constraints

**Surfaces**

- Session, the construction page: `tomorrow/static/session.html`, `tomorrow/static/session-page.js`
- Library: `tomorrow/static/library.html`
- Finished Plan: `tomorrow/templates/plan.html.j2`

**Terminology**

- `CONTEXT.md` is the authority for every term, including the words to avoid.
- Domain terms (Anchor, Flex, Draft, Gap, Drop) belong on the construction page. The finished Plan does not use Anchor, Flex, Draft or Drop; it labels free time "Gap".

**Behavior to preserve**

- To-dos never block Submit and do not carry over to the next Session.
- Warnings appear only after an attempted Submit (shipped; formerly an undecided improvement). Before the first attempt the Session shows no blocker list and rail conflicts are amber. After a blocked Submit a lasting list sits under Submit, titled with the number left, each entry going to its item; rail conflicts turn red, and the list shrinks to nothing as things are resolved.
- Drop applies to Anchors, Flex, Drafts and To-dos. A Dropped item leaves no trace on the Plan. Drop and Reset show a toast naming what happened, with an Undo action.
- Undo and Redo cover Session changes, including Drop and Reset, but never touch a written Plan.
- Editing the library never changes a Plan already written.
- The finished Plan scrolls as one page with nothing sticky. Checklists appear only in Pack & prep, below the timeline, not on timeline blocks.
- Plan ticks live in the browser's `localStorage`, so they do not sync between devices or browsers.

**Technical**

- Python with Jinja2 on a local HTTP server, plus plain HTML, CSS and JavaScript modules. There is no frontend framework or build step.
- Personal data is stored as plain files under `data/`, with no accounts or hosting (ADR 0001).
- Browser tests in `tests/browser/` exercise the pages with Playwright.

## Brand Commitments

The name is Tomorrow. No logo, voice guide or other binding identity has been established.

## Evidence on Hand

- Real routines, templates and checklists in `data/`. These are personal: do not reuse them in anything published.
- Example finished Plans: `plans/2026-09-16.html`, `plans/2026-09-17.html`
- Decision records: `docs/adr/`, `prototype/plan-look/DECISIONS.md`, `prototype/construction-page/DECISIONS.md`

There are no testimonials, usage metrics or outside users. Do not invent any.

## Product Principles

1. **Honesty over completion.** Never make an unrealistic day look finished.
2. **Capture first, resolve before Submit.** Make it easy to add a forgotten item at any point, and keep unresolved items in view.
3. **Dropping is a decision.** Leaving something out is explicit and undoable, never silent.
4. **Construction and Plan share one shape.** Both read as a wake-to-sleep day, so Submit needs no mental translation.
5. **Design for one expert.** Prefer the owner's real routine and vocabulary over generality or onboarding.
