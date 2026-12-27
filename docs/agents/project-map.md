# Project map

| Path | Purpose |
|------|---------|
| `.sandcastle/` | The unattended agent loop (`make sandcastle`). `sandcastle.config.mts`, `sandcastle.config.test.mts`, `Dockerfile`, `project-notes.md` and `CODING_STANDARDS.md` belong to this project. The rest comes from the `sandcastle-loop` pack and is overwritten on update; `pack.json` records its version. |
| `data/` | Personal planning data. Gitignored except `defaults.toml`, which the CLI finds the repo by; never commit anything else here. |
| `docs/` | ADRs (`adr/`), specs (`specs/`), agent docs (`agents/`) and an improvements list. |
| `patches/` | `patch-package` patch for the Sandcastle engine, applied on `npm install`. Pack-owned. |
| `plans/` | Tracked Plan HTML from earlier days. Current Plans are written to the Desktop, not here. |
| `prototype/` | Throwaway design prototypes, each with a `README.md` and `serve.py`. Verdicts live in `DECISIONS.md` or the README; not production code. |
| `research/` | Research notes answering issues. |
| `scripts/` | `setup-icloud.sh` (setup wizard) and `statusline.sh`. |
| `tests/` | pytest for Python (`uv run pytest`); Playwright for the construction page in `browser/` (`npm run test:browser`). `make check` runs both. |
| `tomorrow/` | The app package: `domain.py` is the pure finalization seam, `session.py` the adapter around it, `static/` the construction page, `templates/` the Plan HTML. |
