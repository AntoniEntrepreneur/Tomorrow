#!/usr/bin/env python3
"""Run setup.py against throwaway git repos with a fake `gh` on PATH. Exits non-zero on a failure.

Run it after changing setup.py or one of the templates beside it.
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETUP = HERE.parent / "setup.py"

FAKE_GH = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import json, os, sys
    with open(os.environ["FAKE_GH_LOG"], "a") as log:
        log.write(json.dumps(sys.argv[1:]) + "\\n")
    if sys.argv[1:3] == ["label", "list"]:
        print(open(os.environ["FAKE_GH_LABELS"]).read())
    """
)

failures = []


def check(name, condition, detail=""):
    """Record one assertion, printing it as it runs."""
    print(("ok   " if condition else "FAIL ") + name + (f": {detail}" if detail and not condition else ""))
    if not condition:
        failures.append(name)


class Fixture:
    """A throwaway git repo with a fake `gh` that logs its calls and serves a fixed label list."""

    def __init__(self, tmp, files=None, remote="git@github.com:acme/widget.git", labels=None):
        """Create the repo, commit `files` and set the remote."""
        self.tmp = Path(tmp)
        self.root = self.tmp / "repo"
        self.root.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        gh = self.bin / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.log = self.tmp / "gh.log"
        self.log.touch()
        self.labels = self.tmp / "labels.json"
        self.labels.write_text(json.dumps(labels or []))
        for path, text in (files or {}).items():
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        self.git("init", "-q")
        if remote:
            self.git("remote", "add", "origin", remote)
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "init")

    def git(self, *args):
        """Run git in the repo."""
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def setup(self, *args):
        """Run setup.py in the repo and return the completed process."""
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", FAKE_GH_LOG=str(self.log), FAKE_GH_LABELS=str(self.labels))
        return subprocess.run([sys.executable, str(SETUP), *args], cwd=self.root, env=env, capture_output=True, text=True)

    def gh_calls(self):
        """Return every argv the fake gh received, minus the label listing."""
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        return [c for c in calls if c[:2] != ["label", "list"]]


def test_probe_empty():
    """An empty GitHub repo probes as a blank slate."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        out = f.setup("probe")
        check("probe empty: exit 0", out.returncode == 0, out.stderr)
        facts = json.loads(out.stdout)
        check("probe empty: repo", facts["repo"] == "acme/widget", facts["repo"])
        check("probe empty: no content file", facts["content_file"] is None)
        check("probe empty: no docs", facts["docs"] == [] and not facts["triage_labels"])
        check("probe empty: no labels", facts["labels"] == [])


def test_probe_not_github():
    """A remote off GitHub ends the run with exit code 2."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, remote="https://gitlab.com/acme/widget.git")
        out = f.setup("probe")
        check("probe gitlab: exit 2", out.returncode == 2, out.returncode)
        check("probe gitlab: says why", "GitHub" in out.stderr, out.stderr)


def test_probe_matt_setup():
    """A Matt-style setup reports its block, its triage-labels.md, its languages, folders and local skills."""
    files = {
        "CLAUDE.md": "@AGENTS.md\n",
        "AGENTS.md": "# Widget\n\n## Agent skills\n\n### Issue tracker\n\nSee docs/agents/issue-tracker.md\n",
        "docs/agents/issue-tracker.md": "x\n",
        "docs/agents/triage-labels.md": "x\n",
        "GLOSSARY.md": "x\n",
        "src/app.py": "",
        "web/index.ts": "",
        "node_modules/dep/index.js": "",
        ".claude/skills/notion-sync/SKILL.md": "x\n",
        ".claude/skills/tdd/SKILL.md": "x\n",
        "skills-lock.json": json.dumps({"version": 1, "skills": {"tdd": {}}}),
    }
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files=files, remote="https://github.com/acme/widget", labels=[{"name": "bug", "color": "d73a4a", "description": ""}])
        facts = json.loads(f.setup("probe").stdout)
        check("probe matt: content file", facts["content_file"] == "AGENTS.md", facts["content_file"])
        check("probe matt: matt block", facts["matt_block"] is True)
        check("probe matt: triage labels", facts["triage_labels"] is True)
        check("probe matt: glossary", facts["glossary"] is True and facts["adr"] is False)
        check("probe matt: languages skip vendored", facts["languages"] == ["Python", "TypeScript"], facts["languages"])
        check("probe matt: folders", facts["folders"] == ["docs", "src", "web"], facts["folders"])
        check("probe matt: local skills", facts["local_skills"] == ["notion-sync"], facts["local_skills"])
        check("probe matt: labels", facts["labels"] == ["bug"], facts["labels"])


def test_probe_pointer_list():
    """A pointer list is read back as the docs it links, and is not Matt's block."""
    files = {
        "AGENTS.md": "# W\n\n## Agent skills\n\n- **Layout**: [docs/agents/project-map.md](docs/agents/project-map.md) when x.\n- **Domain language**: [GLOSSARY.md](GLOSSARY.md) before y.\n",
    }
    with tempfile.TemporaryDirectory() as tmp:
        facts = json.loads(Fixture(tmp, files=files).setup("probe").stdout)
        check("probe pointers: links", facts["pointers"] == ["GLOSSARY.md", "docs/agents/project-map.md"], facts["pointers"])
        check("probe pointers: not matt", facts["matt_block"] is False)


def test_render_and_install():
    """Render fills what it can, install refuses placeholders, then copies only the missing docs."""
    files = {
        "src/app.py": "",
        "lib/main.go": "",
        "docs/agents/domain.md": "custom domain doc\n",
        ".claude/skills/a/SKILL.md": "x\n",
        ".claude/skills/b/SKILL.md": "x\n",
    }
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files=files)
        staging = Path(tmp) / "staging"
        out = f.setup("render", str(staging))
        check("render: exit 0", out.returncode == 0, out.stderr)
        labels_md = (staging / "labels.md").read_text()
        check("render: no sandcastle section", "Sandcastle" not in labels_md and "Three families" in labels_md)
        skills_md = (staging / "skills.md").read_text()
        check("render: local skills sentence", "`a` and `b` are the exceptions" in skills_md and "<Local" not in skills_md)
        doc = (staging / "documentation.md").read_text()
        check("render: python seed", "### Python\n\nNo `Args`" in doc)
        check("render: go placeholder", "### Go\n\n<fill: the Go docstring convention" in doc)
        check("render: comment gone", "<!--" not in doc)
        pm = (staging / "project-map.md").read_text()
        check("render: map rows", "| `docs/` |" in pm and "| `lib/` |" in pm and "| `src/` |" in pm and "<folder>" not in pm)

        inside = f.setup("render", str(f.root / "tmp"))
        check("render: refuses repo path", inside.returncode != 0 and not (f.root / "tmp").exists())

        refused = f.setup("install", str(staging), "--apply")
        check("install: refuses placeholders", refused.returncode != 0 and "project-map.md" in refused.stderr, refused.stderr)
        check("install: wrote nothing", not (f.root / "docs/agents/labels.md").exists())

        for name in ("project-map.md", "documentation.md"):
            path = staging / name
            path.write_text(path.read_text().replace("<fill:", "filled:"))
        dry = f.setup("install", str(staging))
        check("install dry: plans", "create docs/agents/labels.md" in dry.stdout and "keep   docs/agents/domain.md" in dry.stdout, dry.stdout)
        check("install dry: wrote nothing", not (f.root / "docs/agents/labels.md").exists())
        applied = f.setup("install", str(staging), "--apply")
        check("install apply: exit 0", applied.returncode == 0, applied.stderr)
        check("install apply: wrote new", (f.root / "docs/agents/labels.md").read_text() == labels_md)
        check("install apply: kept existing", (f.root / "docs/agents/domain.md").read_text() == "custom domain doc\n")


def test_render_empty_and_sandcastle():
    """A repo with Sandcastle and nothing else keeps the Sandcastle family and drops the skills sentence."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".sandcastle/config.json": "{}"})
        staging = Path(tmp) / "staging"
        f.setup("render", str(staging))
        labels_md = (staging / "labels.md").read_text()
        check("render sandcastle: section kept", "## Sandcastle labels" in labels_md and "Four families" in labels_md)
        skills_md = (staging / "skills.md").read_text()
        check("render empty: sentence dropped", "exception" not in skills_md and "hash.\n" in skills_md, skills_md)
        check("render empty: no language notes", "###" not in (staging / "documentation.md").read_text())


def test_labels():
    """Labels creates the missing ones, edits drifted ones, leaves matching and unknown ones alone."""
    existing = [
        {"name": "bug", "color": "D73A4A", "description": "Something shipped behaves wrongly"},
        {"name": "wontfix", "color": "000000", "description": "Will not be actioned"},
        {"name": "custom", "color": "123456", "description": "repo's own"},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, files={".sandcastle/x": ""}, labels=existing)
        dry = f.setup("labels")
        check("labels dry: exit 0", dry.returncode == 0, dry.stderr)
        check("labels dry: ok bug", "ok     bug" in dry.stdout, dry.stdout)
        check("labels dry: edit wontfix", "edit   wontfix (colour 000000 -> ffffff)" in dry.stdout, dry.stdout)
        check("labels dry: create sandcastle", "create sandcastle" in dry.stdout)
        check("labels dry: no gh writes", f.gh_calls() == [])

        f.setup("labels", "--apply")
        calls = f.gh_calls()
        created = [c[2] for c in calls if c[:2] == ["label", "create"]]
        edited = [c[2] for c in calls if c[:2] == ["label", "edit"]]
        check("labels apply: edits", edited == ["wontfix"], edited)
        check("labels apply: creates", "sandcastle" in created and "wayfinder:map" in created and "bug" not in created, created)
        check("labels apply: never deletes", not any(c[1] == "delete" for c in calls))


def test_labels_without_sandcastle():
    """Without .sandcastle/, the plain sandcastle label is not created."""
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp)
        out = f.setup("labels")
        check("labels no sandcastle", "sandcastle" not in out.stdout, out.stdout)


def test_label_descriptions_fit():
    """Every label description fits GitHub's 100-character limit."""
    sys.path.insert(0, str(HERE.parent))
    import setup  # noqa: E402

    long = [n for n, _, d in setup.LABELS + [setup.SANDCASTLE_LABEL] if len(d) > 100]
    check("labels: descriptions fit", not long, long)


def test_label_case_and_repo():
    """A pack label under other capitalisation is edited, not re-created, and every gh call names origin's repo."""
    existing = [{"name": "Bug", "color": "d73a4a", "description": "Something shipped behaves wrongly"}]
    with tempfile.TemporaryDirectory() as tmp:
        f = Fixture(tmp, labels=existing)
        f.git("remote", "add", "upstream", "https://github.com/other/upstream.git")
        f.setup("labels", "--apply")
        calls = f.gh_calls()
        created = [c[2] for c in calls if c[:2] == ["label", "create"]]
        edited = [c for c in calls if c[:2] == ["label", "edit"]]
        check("labels case: not re-created", "bug" not in created, created)
        check("labels case: renamed", edited and edited[0][2] == "Bug" and edited[0][edited[0].index("--name") + 1] == "bug", edited)
        listed = [json.loads(l) for l in f.log.read_text().splitlines()]
        check("labels repo: all calls name origin", all(c[c.index("--repo") + 1] == "acme/widget" for c in listed), listed[:2])


def test_probe_claude_md_with_content():
    """A CLAUDE.md that imports AGENTS.md but has content of its own is not read as a pointer."""
    files = {"CLAUDE.md": "@AGENTS.md\n\n## Agent skills\n\n### Issue tracker\n", "AGENTS.md": "# W\n"}
    with tempfile.TemporaryDirectory() as tmp:
        facts = json.loads(Fixture(tmp, files=files).setup("probe").stdout)
        check("probe mixed claude.md: ambiguous", facts["content_file"] is None, facts["content_file"])


def test_non_ascii_paths():
    """Non-ASCII paths give their real folder and language, not git's quoted form."""
    with tempfile.TemporaryDirectory() as tmp:
        facts = json.loads(Fixture(tmp, files={"docs/r\u00e9sum\u00e9.py": ""}).setup("probe").stdout)
        check("probe non-ascii: folder", facts["folders"] == ["docs"], facts["folders"])
        check("probe non-ascii: language", facts["languages"] == ["Python"], facts["languages"])


for test in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    test()

print(f"\n{len(failures)} failure(s)" if failures else "\nall passed")
sys.exit(1 if failures else 0)
