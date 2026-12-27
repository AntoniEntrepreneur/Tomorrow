#!/usr/bin/env python3
"""Do the mechanical steps of setup-antoni-skills: probe a repo, render its docs, install them, sync its labels.

Run from inside the target repo, as `python3 <skill>/setup.py <command>`:

  probe                    print the repo's facts as JSON; exits 2 when the remote isn't GitHub
  render <dir>             render the six docs into <dir>, a staging folder outside the repo
  install <dir> [--apply]  copy each staged doc that docs/agents/ lacks; never overwrites
  labels [--apply]         create missing labels and fix drifted colours or descriptions; never deletes

`install` and `labels` print their plan and change nothing without --apply.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

DOCS = ["issue-tracker.md", "labels.md", "domain.md", "documentation.md", "project-map.md", "skills.md"]

# A placeholder the model must fill before `install` will write the doc.
FILL = re.compile(r"<fill:[^>]*>")

# Folders whose files say nothing about the repo's own languages.
VENDORED = {"node_modules", "vendor", "third_party", "dist", "build", "target", "venv", "__pycache__"}

LANGUAGES = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".cts": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".java": "Java",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".c": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".cs": "C#",
    ".php": "PHP",
    ".sh": "Shell",
    ".dart": "Dart",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".scala": "Scala",
    ".lua": "Lua",
}

# The note documentation.md carries for a language; one missing here becomes a placeholder.
LANGUAGE_NOTES = {
    "Python": "No `Args` or `Returns` — the signature is typed. `Raises` only where the exception is part of the caller's contract.",
    "TypeScript": "No JSDoc restating a TS type.",
}

# Every label labels.md names, as (name, colour, description). GitHub caps a description at 100 characters.
LABELS = [
    ("ready-for-agent", "0E8A16", "Fully specified, ready for an AFK agent"),
    ("wontfix", "ffffff", "Will not be actioned"),
    ("bug", "d73a4a", "Something shipped behaves wrongly"),
    ("enhancement", "a2eeef", "A change to behaviour that already works"),
    ("documentation", "0075ca", "Docs-only work"),
    ("spec", "a66199", "A specification issue, typically the parent of a to-tickets batch"),
    ("research", "78b5c7", "Answered by reading sources, not by changing code"),
    ("grilling", "654321", "Answered by a conversation that settles a decision"),
    ("future idea", "0b505e", "Worth doing, nobody is doing it, no commitment to when"),
    ("wayfinder:map", "5319E7", "A wayfinder map: the parent of the tickets that chart one destination"),
    ("wayfinder:research", "5319E7", "A map's ticket answered by reading sources"),
    ("wayfinder:prototype", "5319E7", "A map's ticket answered by a throwaway prototype"),
    ("wayfinder:grilling", "5319E7", "A map's ticket answered by a conversation that settles a decision"),
    ("wayfinder:task", "5319E7", "A map's ticket answered by changing code"),
]
SANDCASTLE_LABEL = ("sandcastle", "F9A825", "Admits the issue to Sandcastle with no group: it gets a PR of its own")

GITHUB_REMOTE = re.compile(r"github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$")


def fail(message, code=1):
    """Print an error to stderr and exit."""
    print(f"setup.py: {message}", file=sys.stderr)
    sys.exit(code)


def run(args, cwd=None):
    """Run a command and return its stdout, or None when it fails or isn't installed."""
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    except FileNotFoundError:
        return None
    return result.stdout if result.returncode == 0 else None


def repo_root():
    """Return the root of the git repo around the working directory, or exit."""
    out = run(["git", "rev-parse", "--show-toplevel"])
    if out is None:
        fail("not inside a git repo")
    return Path(out.strip())


def github_repo(root):
    """Return `owner/name` of the first GitHub remote, or None."""
    out = run(["git", "remote", "-v"], cwd=root) or ""
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            match = GITHUB_REMOTE.search(parts[1])
            if match:
                return f"{match.group(1)}/{match.group(2)}"
    return None


def tracked_files(root):
    """Return the repo's tracked paths, skipping dot-folders and vendored folders."""
    out = run(["git", "ls-files", "-z"], cwd=root) or ""
    paths = []
    for line in filter(None, out.split("\0")):
        parts = line.split("/")
        if any(p.startswith(".") for p in parts[:-1]) or any(p in VENDORED for p in parts[:-1]):
            continue
        paths.append(line)
    return paths


def languages(paths):
    """Return the languages the paths are written in, sorted."""
    return sorted({LANGUAGES[Path(p).suffix] for p in paths if Path(p).suffix in LANGUAGES})


def folders(paths):
    """Return the top-level folders that hold tracked files, sorted."""
    return sorted({p.split("/")[0] for p in paths if "/" in p})


def local_skills(root):
    """Return the skills in .claude/skills/ that skills-lock.json doesn't record, sorted."""
    skills_dir = root / ".claude" / "skills"
    if not skills_dir.is_dir():
        return []
    locked = set()
    lock = root / "skills-lock.json"
    if lock.is_file():
        try:
            locked = set(json.loads(lock.read_text(encoding="utf8")).get("skills", {}))
        except (json.JSONDecodeError, AttributeError):
            fail("skills-lock.json is not valid JSON")
    return sorted(e.name for e in skills_dir.iterdir() if e.is_dir() and e.name not in locked)


def content_file(root):
    """Return which of AGENTS.md / CLAUDE.md holds the content, or None when neither or both do."""
    agents, claude = root / "AGENTS.md", root / "CLAUDE.md"
    if claude.is_file() and agents.is_file():
        lines = [line.strip() for line in claude.read_text(encoding="utf8").splitlines() if line.strip()]
        return "AGENTS.md" if lines == ["@AGENTS.md"] else None
    if agents.is_file():
        return "AGENTS.md"
    if claude.is_file():
        return "CLAUDE.md"
    return None


def matt_block(text):
    """Say whether the text has Matt's `## Agent skills` block: that heading with `###` subsections."""
    match = re.search(r"^## Agent skills\s*$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return bool(match and re.search(r"^### ", match.group(1), re.M))


def pointers(text):
    """Return the docs/agents/ docs and GLOSSARY.md the text already links to, sorted."""
    found = set(re.findall(r"\]\((docs/agents/[^)#\s]+)", text))
    if "](GLOSSARY.md)" in text:
        found.add("GLOSSARY.md")
    return sorted(found)


def gh_labels(repo):
    """Return the repo's labels as {lowercased name: (name, colour, description)}, or None when gh fails.

    Keyed by lowercase because GitHub label names are case-insensitive.
    """
    out = run(["gh", "label", "list", "--repo", repo, "--limit", "1000", "--json", "name,color,description"])
    if out is None:
        return None
    return {l["name"].lower(): (l["name"], l["color"], l.get("description") or "") for l in json.loads(out)}


def probe(root):
    """Collect every fact the skill's Explore step needs."""
    repo = github_repo(root)
    if repo is None:
        fail("no GitHub remote: this skill only writes the GitHub tracker", code=2)
    paths = tracked_files(root)
    content = content_file(root)
    text = (root / content).read_text(encoding="utf8") if content else ""
    docs_dir = root / "docs" / "agents"
    labels = gh_labels(repo)
    return {
        "repo": repo,
        "agents_md": (root / "AGENTS.md").is_file(),
        "claude_md": (root / "CLAUDE.md").is_file(),
        "content_file": content,
        "pointers": pointers(text),
        "matt_block": matt_block(text),
        "docs": sorted(p.name for p in docs_dir.glob("*.md")) if docs_dir.is_dir() else [],
        "triage_labels": (docs_dir / "triage-labels.md").is_file(),
        "glossary": (root / "GLOSSARY.md").is_file(),
        "adr": (root / "docs" / "adr").is_dir(),
        "sandcastle": (root / ".sandcastle").is_dir(),
        "languages": languages(paths),
        "folders": folders(paths),
        "local_skills": local_skills(root),
        "labels": None if labels is None else sorted(name for name, _, _ in labels.values()),
    }


def replace_once(text, old, new):
    """Replace `old` exactly once, or exit: a template that drifted must not render silently wrong."""
    if text.count(old) != 1:
        fail(f"template drifted: expected one {old[:40]!r}")
    return text.replace(old, new)


def render_labels(sandcastle):
    """Render labels.md, dropping the Sandcastle family when the repo doesn't run Sandcastle."""
    text = (HERE / "labels.md").read_text(encoding="utf8")
    if sandcastle:
        return text
    text = replace_once(
        text,
        "Four families, and an issue may carry one from each: **triage** says what state it is in, **descriptive** says what it is, **wayfinder** marks a map's children, **sandcastle** decides which PR its work lands in.",
        "Three families, and an issue may carry one from each: **triage** says what state it is in, **descriptive** says what it is, **wayfinder** marks a map's children.",
    )
    head, sep, _ = text.partition("\n## Sandcastle labels\n")
    if not sep:
        fail("template drifted: no Sandcastle section in labels.md")
    return head.rstrip("\n") + "\n"


def render_skills(local):
    """Render skills.md, naming the local skills with no lock entry."""
    text = (HERE / "skills.md").read_text(encoding="utf8")
    match = re.search(r" <Local skills with no lock entry[^>]*>", text)
    if not match:
        fail("template drifted: no local-skills placeholder in skills.md")
    names = [f"`{s}`" for s in local]
    if not names:
        sentence = ""
    elif len(names) == 1:
        sentence = f" {names[0]} is the exception: local to this repo, with no lock entry."
    else:
        listed = ", ".join(names[:-1]) + f" and {names[-1]}"
        sentence = f" {listed} are the exceptions: local to this repo, with no lock entry."
    return text[: match.start()] + sentence + text[match.end() :]


def render_project_map(dirs):
    """Render project-map.md with one row per top-level folder and its purpose left to fill."""
    text = (HERE / "project-map.md").read_text(encoding="utf8")
    match = re.search(r"^\| `<folder>/` \|.*\|\n?", text, re.M)
    if not match:
        fail("template drifted: no placeholder row in project-map.md")
    hint = "what it holds, and anything an agent must know before working there"
    rows = [f"| `{d}/` | <fill: {hint}> |\n" for d in dirs] or [f"| `<fill: folder>/` | <fill: {hint}> |\n"]
    return text[: match.start()] + "".join(rows) + text[match.end() :]


def render_documentation(langs):
    """Render documentation.md with one note per language, seeded where the template has a seed."""
    text = (HERE / "documentation.md").read_text(encoding="utf8")
    match = re.search(r"<!-- One \"### <Language>\" note per language.*?-->\n", text, re.S)
    if not match:
        fail("template drifted: no language-notes comment in documentation.md")
    notes = []
    for lang in langs:
        note = LANGUAGE_NOTES.get(lang, f"<fill: the {lang} docstring convention, or drop this note>")
        notes.append(f"### {lang}\n\n{note}\n\n")
    return text[: match.start()] + "".join(notes) + text[match.end() :].lstrip("\n")


def render(root, staging):
    """Render all six docs into the staging folder."""
    staging = staging.resolve()
    if staging == root or root in staging.parents:
        fail(f"{staging} is inside the repo: stage the docs somewhere else, such as $TMPDIR")
    paths = tracked_files(root)
    rendered = {
        "issue-tracker.md": (HERE / "issue-tracker.md").read_text(encoding="utf8"),
        "labels.md": render_labels((root / ".sandcastle").is_dir()),
        "domain.md": (HERE / "domain.md").read_text(encoding="utf8"),
        "documentation.md": render_documentation(languages(paths)),
        "project-map.md": render_project_map(folders(paths)),
        "skills.md": render_skills(local_skills(root)),
    }
    staging.mkdir(parents=True, exist_ok=True)
    for name, text in rendered.items():
        (staging / name).write_text(text, encoding="utf8")
        left = len(FILL.findall(text))
        print(f"{name}: {left} placeholder(s) to fill" if left else f"{name}: ready")


def install(root, staging, apply):
    """Copy each staged doc that docs/agents/ lacks; refuse while a doc to copy holds a placeholder."""
    target = root / "docs" / "agents"
    plan, unfilled = [], []
    for name in DOCS:
        source = staging / name
        if (target / name).exists():
            plan.append((name, "keep", None))
            continue
        if not source.is_file():
            fail(f"{source} is missing: run `render` first")
        text = source.read_text(encoding="utf8")
        for number, line in enumerate(text.splitlines(), 1):
            if FILL.search(line):
                unfilled.append(f"{source}:{number}: {line.strip()}")
        plan.append((name, "create", source))
    if unfilled:
        fail("placeholders left in staged docs:\n" + "\n".join(unfilled))
    for name, action, _ in plan:
        note = "exists, converge it by hand" if action == "keep" else "new"
        print(f"{action:6} docs/agents/{name} ({note})")
    if not apply:
        print("dry run: rerun with --apply to write")
        return
    target.mkdir(parents=True, exist_ok=True)
    for name, action, source in plan:
        if action == "create":
            shutil.copyfile(source, target / name)


def wanted_labels(root):
    """Return the labels this repo should carry: the table, plus `sandcastle` when it runs Sandcastle."""
    return LABELS + ([SANDCASTLE_LABEL] if (root / ".sandcastle").is_dir() else [])


def labels(root, apply):
    """Create the labels the tracker lacks and fix the drifted ones; never delete one."""
    repo = github_repo(root)
    if repo is None:
        fail("no GitHub remote: this skill only writes the GitHub tracker", code=2)
    existing = gh_labels(repo)
    if existing is None:
        fail("`gh label list` failed: check `gh auth status`")
    commands = []
    for name, colour, description in wanted_labels(root):
        if name.lower() not in existing:
            print(f"create {name} ({colour}, {description!r})")
            commands.append(["gh", "label", "create", name, "--repo", repo, "--color", colour, "--description", description])
            continue
        have_name, have_colour, have_description = existing[name.lower()]
        changes = []
        if have_name != name:
            changes.append(f"name {have_name} -> {name}")
        if have_colour.lower() != colour.lower():
            changes.append(f"colour {have_colour} -> {colour}")
        if have_description != description:
            changes.append(f"description {have_description!r} -> {description!r}")
        if changes:
            print(f"edit   {name} ({'; '.join(changes)})")
            commands.append(["gh", "label", "edit", have_name, "--repo", repo, "--name", name, "--color", colour, "--description", description])
        else:
            print(f"ok     {name}")
    if not apply:
        print("dry run: rerun with --apply to change the tracker")
        return
    for command in commands:
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            fail(f"{' '.join(command[:4])} failed: {result.stderr.strip()}")


def main(argv):
    """Dispatch the subcommand."""
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    command, rest = argv[0], argv[1:]
    apply = "--apply" in rest
    rest = [a for a in rest if a != "--apply"]
    root = repo_root()
    if command == "probe" and not rest:
        print(json.dumps(probe(root), indent=2))
    elif command == "render" and len(rest) == 1:
        render(root, Path(rest[0]))
    elif command == "install" and len(rest) == 1:
        install(root, Path(rest[0]), apply)
    elif command == "labels" and not rest:
        labels(root, apply)
    else:
        fail(f"usage: see `python3 {sys.argv[0]} --help`")


if __name__ == "__main__":
    main(sys.argv[1:])
