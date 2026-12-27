# Coding standards

Triggered pointers into this repo's standards. Read a doc when its trigger fires. Paths are repo-root-relative.

## Architecture

- `docs/adr/0002-session-is-adapter-not-domain.md` when the diff touches `tomorrow/domain.py`, `tomorrow/session.py` or `tomorrow/session_http.py`: construction rules live in the Session module, not in the domain or the HTTP handler.
- `docs/adr/0003-clock-times-as-minutes-since-wake.md` when the diff compares, orders or bounds-checks clock times, in Python or in `tomorrow/static/`.
- `docs/adr/` when the diff changes a rule an ADR already owns. If the change contradicts one, surface the contradiction instead of silently overriding it (`docs/agents/domain.md`).

## Docstrings and comments

`docs/agents/documentation.md` when the diff adds or edits a docstring, comment or prose doc.

## Tests

`tests/browser/README.md` when the diff adds or changes a browser test.

## Domain language

`CONTEXT.md` when the diff introduces or renames a concept, type, function or test name: use the glossary term and check that entry's `_Avoid_` line.
