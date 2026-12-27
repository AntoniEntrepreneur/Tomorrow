---
name: setup-antoni-skills
description: "Set up a repo's agent docs (issue tracker, labels, domain docs, documentation rules, project map, skills) and the AGENTS.md pointers to them. Run once per repo, or again to converge an older setup."
disable-model-invocation: true
---

# Setup Antoni's skills

Scaffold the `docs/agents/` layer the engineering skills read, in the shape the seed templates in this folder carry, and point `AGENTS.md` / `CLAUDE.md` at each doc. Issues live on GitHub.

The run **converges**: a repo with nothing gets every doc; a repo set up earlier (by this skill or by `setup-matt-pocock-skills`) keeps what it has and gains what's missing. Explore, show a draft, let the user edit it, then write.

[setup.py](./setup.py) does the mechanical steps. Run it from the target repo's root as `python3 <this skill's folder>/setup.py <command>`; its `--help` lists the commands. `install` and `labels` print a plan and change nothing until rerun with `--apply`. You do what needs judgement: filling placeholders, converging docs that already exist, and the pointer lines.

## 1. Explore

Run `setup.py probe`. It prints JSON; a non-zero exit with "no GitHub remote" ends the run: tell the user this skill only writes the GitHub tracker.

| Key | Meaning |
|---|---|
| `repo` | the GitHub `owner/name` |
| `agents_md`, `claude_md`, `content_file` | which files exist and which holds the content; `content_file` is null when neither exists or both hold content |
| `pointers`, `matt_block` | the docs the content file already links, and whether it has Matt's `## Agent skills` block (that heading with `###` subsections) |
| `docs`, `triage_labels` | the docs already in `docs/agents/`, and whether Matt's `triage-labels.md` is among them |
| `glossary`, `adr`, `sandcastle` | whether `GLOSSARY.md`, `docs/adr/` and `.sandcastle/` exist |
| `languages`, `folders`, `local_skills` | what `render` fills in from, shown so the draft can be checked |
| `labels` | the label names on `repo`, or null when `gh` failed |

With `content_file` null and both files present, read them and judge which holds the content.

## 2. Draft

Run `setup.py render "${TMPDIR:-/tmp}/agent-docs"`. It writes all six docs to that staging folder (never inside the repo) and says how many `<fill: …>` placeholders each holds:

- `issue-tracker.md`, `domain.md`: the templates verbatim.
- `labels.md`: without `.sandcastle/`, the Sandcastle section and family are already dropped.
- `skills.md`: the local skills with no lock entry are already named.
- `project-map.md`: one row per top-level folder; fill each purpose from what the folder holds, and anything an agent must know before working there, such as where tests run from. Delete rows for folders not worth a line.
- `documentation.md`: one note per language; Python and TypeScript come seeded, fill the others or drop the note.

Fill the placeholders in the staged copies of the docs `docs/agents/` lacks.

**Converging an existing doc**: rewrite its staged copy as the repo's doc plus what it lacks: keep every line the repo's doc already has, including its own sections and wording, and add only the staged sections it is missing. A `triage-labels.md` folds into the staged `labels.md`: its rows become the Triage labels table. Nothing in the repo changes before step 4.

Then draft the pointer lines for the content file. One bold-topic line per doc, each ending on the trigger that sends an agent there:

```markdown
- **Layout** — [docs/agents/project-map.md](docs/agents/project-map.md) when locating packages or test roots.
- **Domain language** — [GLOSSARY.md](GLOSSARY.md) before naming concepts; [docs/agents/domain.md](docs/agents/domain.md) for glossary and ADR consumption.
- **Documentation** — [docs/agents/documentation.md](docs/agents/documentation.md) before writing a doc, docstring, or comment.
- **Skills** — [docs/agents/skills.md](docs/agents/skills.md) before editing a skill under `.claude/skills/`.
- **Issues** — [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md) when creating, fetching, labelling, or closing GitHub issues; [docs/agents/labels.md](docs/agents/labels.md) when choosing a label to apply, or reading what one already applied commits you to.
```

Without a `GLOSSARY.md`, the Domain language line points at `domain.md` alone. Lines the file already has for the same doc (`pointers`) stay as they are. Matt's `## Agent skills` block is replaced by these lines. With neither file present, ask the user which to create, and draft a `# <project name>` heading and a one-line description from the README above the list.

## 3. Confirm

Run `setup.py install "${TMPDIR:-/tmp}/agent-docs"` and `setup.py labels` without `--apply`. Show the user each new doc as staged, each converged doc's diff against the repo's copy (`diff docs/agents/<doc> <staging>/<doc>`), the pointer lines, and the labels plan (what it creates, and what it edits back to the pack's colour and description). Done when the user approves, with their edits applied to the staged copies.

## 4. Write

Run `setup.py install "${TMPDIR:-/tmp}/agent-docs" --apply`: it copies each staged doc `docs/agents/` lacks, never overwrites one, and refuses while a doc it would copy still holds a placeholder. Copy each approved converged doc over the repo's own, delete a folded `triage-labels.md`, and write the pointer lines. Then run `setup.py labels --apply`: it creates the missing labels and edits drifted ones, and never deletes a label. The pack's colours and descriptions live in `setup.py`'s `LABELS` table, so every repo reads the same.

## 5. Done

Report each doc written (new or converged), the labels created or edited, and the skills that now read them: `to-spec`, `to-tickets`, `implement-spec`, `code-review`, `wayfinder` and `triage` read the tracker and labels; every skill that names domain concepts reads `domain.md`. The docs are the repo's own from here: edit them directly, and rerun this skill after changing a template here.

After changing `setup.py` or a template, run `python3 test/run.py` from this folder.
