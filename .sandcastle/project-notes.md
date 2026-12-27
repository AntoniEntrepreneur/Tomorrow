## Targeted tests

`uv run pytest tests/test_x.py` for Python, `node --test tests/browser/x.test.cjs`
for one browser test file. `make check` runs everything. There is no formatter or
type checker.

## Third-party CLIs

None beyond `gh`. EventKit (iCloud) exists only on macOS, so in the sandbox the
iCloud import returns nothing; tests fake it.

## Screenshots

For a visual change, start the app with
`BROWSER=true uv run tomorrow >/tmp/app.log 2>&1 &`, then
`chromium --headless --no-sandbox --screenshot=/tmp/shot.png --window-size=1280,900 http://127.0.0.1:8765`.
The app writes `data/session.json`, which git ignores.

## Glossary

Use the canonical terms from CONTEXT.md, never these: {{AVOID_TERMS}}
