#!/usr/bin/env python3
"""Do the mechanical steps of setup-sandcastle: fetch the pack, guard edits, copy, wire, check agents, record, verify.

Run from inside the target repo, as `python3 <skill>/setup.py <command>`. <dir> is a staging folder
outside the repo: `fetch` fills it and every later command reads the pack from it.

  probe                             print the repo's facts as JSON; exits 2 in the loop's source repo
  fetch <dir> [--version TAG]       clone the pack (newest tag by default) into <dir>; exits 2 in the source repo
  guard <dir>                       diff each pack-owned file edited since the last install; exits 3 when any is
  copy <dir> [--overwrite PATH]...  copy the pack-owned files in and delete the ones upstream dropped
  wire <dir>                        pin the engine, add the dev tools and scripts to package.json, run npm install
  agents <dir>                      check the Dockerfile and config, merge the git guard hooks, add skills, include the Makefile
  record <dir>                      write .sandcastle/pack.json
  chores                            name the .env keys still missing and create the `sandcastle` label
  verify                            run the pack's tests and one dry run per agent, and report each exit code

`copy`, `wire`, `agents`, `record` and `chores` print their plan and change nothing without --apply.
`copy --apply` refuses while a pack-owned file was edited here, unless that path is passed with --overwrite.
"""

import argparse
import copy as copying
import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

PACK_REPO = "AntoniEntrepreneur/sandcastle-loop"
# Tests point this at a local repo.
PACK_URL = os.environ.get("SANDCASTLE_PACK_URL", f"https://github.com/{PACK_REPO}")
SKILLS_REPO = "AntoniEntrepreneur/skills"

PACK_JSON = ".sandcastle/pack.json"
SOURCE_MARKER = ".sandcastle/lib/exportPlan.mts"
CONFIG = ".sandcastle/sandcastle.config.mts"
DOCKERFILE = ".sandcastle/Dockerfile"
ENV_FILE = ".sandcastle/.env"
MAKE_INCLUDE = ".sandcastle/sandcastle.mk"
EXAMPLE_DOCKERFILE = "examples/iletobedzie/Dockerfile"

# The guard is pack-owned; a pack that doesn't ship it yet gets this skill's copy.
GUARD_PATH = ".agents/hooks/git_guard.py"

ENV_KEYS = ["CLAUDE_CODE_OAUTH_TOKEN", "GH_TOKEN"]
SANDCASTLE_LABEL = ("sandcastle", "F9A825", "Admits the issue to Sandcastle with no group: it gets a PR of its own")

# The agent the loop runs when no --implementer is given.
DEFAULT_AGENT = "claude"


def guard_hook(matcher, command, timeout=None, key="hooks"):
    """Build a PreToolUse hook fragment that runs one command on one matcher."""
    hook = {"type": "command", "command": command}
    if timeout:
        hook["timeout"] = timeout
    return {key: {"PreToolUse": [{"matcher": matcher, "hooks": [hook]}]}}


# Used when the pack's manifest.json has no `agents` key, in the manifest's own schema.
FALLBACK = {
    "agents": {
        "claude": {
            "hooksFile": ".claude/settings.json",
            "guardHook": guard_hook("Bash", 'python3 "$CLAUDE_PROJECT_DIR"/.agents/hooks/git_guard.py claude'),
            "skillsDir": ".claude/skills",
            "configFields": {"required": [], "optional": []},
            "dockerfile": [r"claude\.ai/install\.sh"],
            "signIn": "CLAUDE_CODE_OAUTH_TOKEN",
        },
        "agy": {
            "hooksFile": ".agents/hooks.json",
            # agy runs hook commands from .agents/, hence the relative path.
            "guardHook": guard_hook("run_command", "python3 hooks/git_guard.py agy", key="git-guard"),
            "skillsDir": ".agents/skills",
            "configFields": {"required": [], "optional": []},
            "dockerfile": [r"antigravity\.google/cli/install\.sh"],
            "signIn": "agy",
        },
        "codex": {
            "hooksFile": ".codex/hooks.json",
            # The sandbox installs Codex hooks at user level, so the path starts from the repo root.
            "guardHook": guard_hook("^Bash$", 'python3 "$(git rev-parse --show-toplevel)/.agents/hooks/git_guard.py" codex', timeout=10),
            "skillsDir": ".agents/skills",
            "configFields": {"required": ["codexHooksFile"], "optional": ["codexRulesDir"]},
            "dockerfile": [r"npm install -g --prefix /home/agent/\.local @openai/codex@", r"mkdir -p /home/agent/\.codex/sessions"],
            "signIn": "codex login",
        },
    },
    "dockerfileShared": [r"^ARG AGENT_UID", r"^ARG AGENT_GID", r"/home/agent/\.local/bin", r"\bgit\b", r"\bgh\b", r"python3", r'ENTRYPOINT \["sleep", "infinity"\]'],
    "skills": {"pr": [".sandcastle/pr-prompt.md"], "tdd": [".sandcastle/implement-prompt.md"]},
}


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


def run_or_fail(args, cwd=None):
    """Run a command, streaming its output, and exit when it fails."""
    try:
        result = subprocess.run(args, cwd=cwd)
    except FileNotFoundError:
        fail(f"{args[0]} is not installed")
    if result.returncode != 0:
        fail(f"`{' '.join(args)}` exited {result.returncode}")


def repo_root():
    """Return the root of the git repo around the working directory, or exit."""
    out = run(["git", "rev-parse", "--show-toplevel"])
    if out is None:
        fail("not inside a git repo")
    return Path(out.strip())


def sha256(path):
    """Return the hex SHA-256 of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path, default=None):
    """Read a JSON file, returning `default` when it is missing, and exit when it doesn't parse."""
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except json.JSONDecodeError as error:
        fail(f"{path} is not valid JSON: {error}")


def write_json(path, data):
    """Write JSON with two-space indent and a trailing newline, creating parent folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def is_source(root):
    """Say whether this repo is the loop's source: it exports the pack and never installs from it."""
    return (root / SOURCE_MARKER).is_file() and not (root / PACK_JSON).is_file()


def installed(root):
    """Return the recorded pack.json, or None on an install."""
    return read_json(root / PACK_JSON)


class Pack:
    """A fetched pack in a staging folder: its manifest, its version and the agent table it brings."""

    def __init__(self, staging):
        """Load <staging>/pack/manifest.json and <staging>/version, or exit pointing at `fetch`."""
        self.dir = Path(staging).resolve() / "pack"
        self.manifest = read_json(self.dir / "manifest.json")
        version_file = Path(staging).resolve() / "version"
        if self.manifest is None or not version_file.is_file():
            fail(f"no pack in {staging}: run `fetch {staging}` first")
        self.version = version_file.read_text(encoding="utf8").strip()
        self.fallback = "agents" not in self.manifest
        table = FALLBACK if self.fallback else self.manifest
        self.agents = table["agents"]
        self.dockerfile_shared = table.get("dockerfileShared", FALLBACK["dockerfileShared"])
        self.skills = table.get("skills", FALLBACK["skills"])

    def note_fallback(self):
        """Say so when the agent table comes from this script rather than the pack."""
        if self.fallback:
            print(f"note: {self.version}'s manifest.json has no `agents` key: using setup.py's built-in table")

    def files(self):
        """Return the pack-owned paths, the guard included even when the manifest doesn't list it yet."""
        paths = list(self.manifest.get("files", []))
        if GUARD_PATH not in paths:
            paths.append(GUARD_PATH)
        return paths

    def source(self, path):
        """Return where a pack-owned path's content comes from."""
        if path == GUARD_PATH and not (self.dir / path).is_file():
            return HERE / "git_guard.py"
        return self.dir / path


def probe(root):
    """Collect the facts that decide what kind of run this is."""
    if is_source(root):
        fail(f"{SOURCE_MARKER} without {PACK_JSON}: this is the loop's source repo, which exports the pack and never installs it", code=2)
    record = installed(root)
    package = read_json(root / "package.json", {})
    return {
        "mode": "update" if record else "install",
        "version": record.get("version") if record else None,
        "engineVersion": record.get("engineVersion") if record else None,
        "package_json": (root / "package.json").is_file(),
        "engine_dependency": package.get("dependencies", {}).get("@ai-hero/sandcastle"),
        "makefile": (root / "Makefile").is_file(),
        "project_files": {p: (root / p).is_file() for p in [CONFIG, DOCKERFILE, ".sandcastle/project-notes.md", ".sandcastle/CODING_STANDARDS.md", ".sandcastle/sandcastle.config.test.mts"]},
        "env_file": (root / ENV_FILE).is_file(),
        "host_codex": host_codex_version(),
    }


def fetch(root, staging, version):
    """Resolve the version and shallow-clone the pack into <staging>/pack."""
    if is_source(root):
        fail("this is the loop's source repo, which exports the pack and never installs it", code=2)
    staging = Path(staging).resolve()
    if staging == root or root in staging.parents:
        fail(f"{staging} is inside the repo: stage the pack somewhere else, such as $TMPDIR")
    if (staging / "pack").exists():
        fail(f"{staging / 'pack'} already exists: pick an empty staging folder")
    if version is None:
        out = run(["gh", "api", f"repos/{PACK_REPO}/tags", "--jq", ".[0].name"])
        if out is None:
            fail("`gh api` failed: check `gh auth status`")
        version = out.strip()
        if not version:
            fail(f"{PACK_REPO} has no tags: no export has been merged yet")
    staging.mkdir(parents=True, exist_ok=True)
    run_or_fail(["git", "clone", "--quiet", "--depth", "1", "--branch", version, PACK_URL, str(staging / "pack")])
    (staging / "version").write_text(version + "\n", encoding="utf8")
    pack = Pack(staging)
    record = installed(root)
    mode = f"update from {record.get('version')}" if record else "install"
    print(f"fetched {version} (engine {pack.manifest.get('engineVersion')}) into {pack.dir}: {mode}")
    pack.note_fallback()


def edited(root, pack):
    """Return {path: why} for each pack-owned file in the repo that a copy would lose an edit to.

    A file that already matches the new pack is never edited, so a rerun after an interrupted update
    passes. Otherwise a recorded file is edited when its hash differs from pack.json's, and a file
    pack.json doesn't record is edited when it exists here at all.
    """
    record = installed(root) or {}
    recorded = record.get("files", {})
    found = {}
    for path in sorted(set(recorded) | set(pack.files())):
        target = root / path
        if not target.is_file():
            continue
        source = pack.source(path)
        if source.is_file() and target.read_bytes() == source.read_bytes():
            continue
        if path in recorded:
            if sha256(target) != recorded[path]:
                found[path] = "edited since the last install"
        elif path == GUARD_PATH:
            found[path] = "exists here and differs from the pack's guard: an earlier setup-sandcastle copied it in unrecorded, or it is the project's own guard, which belongs at another path"
        elif path in pack.files():
            found[path] = "exists here, untracked by pack.json, and differs from the pack"
    return found


def guard(root, staging):
    """Show the diff for every pack-owned file a copy would overwrite or delete; exit 3 when there is one."""
    pack = Pack(staging)
    found = edited(root, pack)
    if not found:
        print("ok: no pack-owned file was edited here")
        return
    for path, why in found.items():
        source = pack.source(path)
        theirs = source.read_text(encoding="utf8", errors="replace").splitlines(keepends=True) if source.is_file() else []
        ours = (root / path).read_text(encoding="utf8", errors="replace").splitlines(keepends=True)
        label = f"pack/{path}" if source.is_file() else f"pack/{path} (dropped upstream)"
        print(f"edited {path}: {why}")
        sys.stdout.writelines(difflib.unified_diff(ours, theirs, f"project/{path}", label))
        print()
    sys.exit(3)


def copy(root, staging, overwrite, apply):
    """Copy every pack-owned file in and delete the ones the new version dropped."""
    pack = Pack(staging)
    record = installed(root) or {}
    found = edited(root, pack)
    blocked = [p for p in found if p not in overwrite]
    plan = []
    for path in pack.files():
        source, target = pack.source(path), root / path
        if not source.is_file():
            fail(f"the pack lists {path} but doesn't hold it")
        if not target.exists():
            plan.append(("create", path))
        elif target.read_bytes() != source.read_bytes():
            plan.append(("update", path))
        else:
            plan.append(("same", path))
    for path in sorted(set(record.get("files", {})) - set(pack.files())):
        if (root / path).exists():
            plan.append(("delete", path))
    for action, path in plan:
        if action != "same":
            mark = " (edited here: blocked)" if path in blocked else " (edited here: overwriting)" if path in found else ""
            print(f"{action:6} {path}{mark}")
    print(f"{sum(a == 'same' for a, _ in plan)} file(s) already match the pack")
    if blocked:
        fail("edited pack-owned files: settle each with the user, then rerun with --overwrite <path> for each:\n" + "\n".join(f"  {p}" for p in blocked))
    if not apply:
        print("dry run: rerun with --apply to write")
        return
    for action, path in plan:
        target = root / path
        if action in ("create", "update"):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pack.source(path), target)
            shutil.copymode(pack.source(path), target)
        elif action == "delete":
            target.unlink()


def wire(root, staging, apply):
    """Pin the engine, add tsx and patch-package and the two scripts to package.json, then npm install."""
    pack = Pack(staging)
    engine = pack.manifest.get("engineVersion")
    if not engine:
        fail("the pack's manifest.json has no engineVersion")
    path = root / "package.json"
    package = read_json(path, {"name": root.name, "private": True})
    changes, conflicts = [], []
    deps = package.setdefault("dependencies", {})
    if deps.get("@ai-hero/sandcastle") != engine:
        changes.append(f"dependencies.@ai-hero/sandcastle: {deps.get('@ai-hero/sandcastle')} -> {engine}")
        deps["@ai-hero/sandcastle"] = engine
    scripts = package.setdefault("scripts", {})
    wanted = {"sandcastle": "npx tsx .sandcastle/main.mts", "postinstall": "patch-package"}
    for name, command in wanted.items():
        have = scripts.get(name)
        if have is None:
            changes.append(f"scripts.{name}: add {command!r}")
            scripts[name] = command
        elif command not in have:
            conflicts.append(f"scripts.{name} is {have!r}: make it run {command!r} by hand")
    dev = package.get("devDependencies", {})
    missing_dev = [d for d in ("tsx", "patch-package") if d not in dev]
    if not path.is_file():
        print("create package.json")
    for change in changes:
        print(f"set    {change}")
    for conflict in conflicts:
        print(f"keep   {conflict}")
    install = ["npm", "install", "--save-dev", *missing_dev] if missing_dev else ["npm", "install"]
    print(f"run    {' '.join(install)}")
    if not apply:
        print("dry run: rerun with --apply to write and install")
        return
    if changes or not path.is_file():
        write_json(path, package)
    run_or_fail(install, cwd=root)


def host_codex_version():
    """Return the host's Codex version, or None when Codex isn't installed."""
    out = run(["codex", "--version"])
    match = re.search(r"(\d+\.\d+\.\d+[\w.-]*)", out or "")
    return match.group(1) if match else None


def codex_pin(text):
    """Return the Codex version a Dockerfile pins, or None."""
    match = re.search(r"@openai/codex@([\w.-]+)", text)
    return match.group(1) if match else None


def contains_command(node, command):
    """Say whether any `command` value anywhere in a JSON tree equals `command`."""
    if isinstance(node, dict):
        return node.get("command") == command or any(contains_command(v, command) for v in node.values())
    if isinstance(node, list):
        return any(contains_command(v, command) for v in node)
    return False


def commands(node):
    """Return every `command` value in a JSON tree."""
    if isinstance(node, dict):
        own = [node["command"]] if isinstance(node.get("command"), str) else []
        return own + [c for v in node.values() for c in commands(v)]
    if isinstance(node, list):
        return [c for v in node for c in commands(v)]
    return []


def deep_merge(base, extra):
    """Merge `extra` into `base`: objects merge key by key, lists gain the items they lack."""
    for key, value in extra.items():
        if key not in base:
            base[key] = copying.deepcopy(value)
        elif isinstance(base[key], dict) and isinstance(value, dict):
            deep_merge(base[key], value)
        elif isinstance(base[key], list) and isinstance(value, list):
            base[key].extend(copying.deepcopy(v) for v in value if v not in base[key])
        else:
            fail(f"cannot merge {key!r}: the file holds {type(base[key]).__name__}, the guard needs {type(value).__name__}")
    return base


def has_skill(root, skills_dir, name):
    """Say whether a skills folder holds a skill."""
    return (root / skills_dir / name / "SKILL.md").is_file()


def agents(root, staging, apply):
    """Report the Dockerfile and config needs, and plan the hooks, skills and Makefile changes."""
    pack = Pack(staging)
    pack.note_fallback()
    missing = 0

    print("Dockerfile (report only: fix it by hand)")
    dockerfile = root / DOCKERFILE
    text = dockerfile.read_text(encoding="utf8") if dockerfile.is_file() else ""
    if not text:
        print(f"  missing {DOCKERFILE}")
    checks = [("shared", p) for p in pack.dockerfile_shared] + [(a, p) for a, spec in pack.agents.items() for p in spec.get("dockerfile", [])]
    for who, pattern in checks:
        ok = re.search(pattern, text, re.M) is not None
        missing += not ok
        print(f"  {'ok     ' if ok else 'missing'} {who}: /{pattern}/")
    if "codex" in pack.agents:
        host = host_codex_version()
        example = pack.dir / EXAMPLE_DOCKERFILE
        want = host or (codex_pin(example.read_text(encoding="utf8")) if example.is_file() else None)
        source = "the host's `codex --version`" if host else "the example's pin"
        have = codex_pin(text)
        if want and have != want:
            missing += 1
        state = "ok     " if want and have == want else "differs" if have else "missing"
        print(f"  {state} codex pin: Dockerfile has {have}, want {want} from {source}")

    print(f"Config fields in {CONFIG} (report only)")
    config = (root / CONFIG).read_text(encoding="utf8") if (root / CONFIG).is_file() else ""
    for name, spec in pack.agents.items():
        fields = spec.get("configFields", {})
        for field in fields.get("required", []):
            ok = re.search(rf"\b{re.escape(field)}\s*:", config) is not None
            missing += not ok
            print(f"  {'ok     ' if ok else 'missing'} {name}: {field} (required)")
        for field in fields.get("optional", []):
            ok = re.search(rf"\b{re.escape(field)}\s*:", config) is not None
            print(f"  {'ok     ' if ok else 'unset  '} {name}: {field} (optional: set it if the project has its subject)")

    print("Git guard hooks")
    merges = {}
    for name, spec in pack.agents.items():
        path = spec["hooksFile"]
        data = merges.get(path) or read_json(root / path, {})
        wanted = commands(spec["guardHook"])
        if all(contains_command(data, c) for c in wanted):
            print(f"  ok      {name}: {path}")
            continue
        others = [c for c in commands(data) if "guard" in c]
        note = f" (its own guard stays: {others[0]})" if others else ""
        print(f"  merge   {name}: {path}{note}")
        merges[path] = deep_merge(data, spec["guardHook"])

    print("Skills")
    dirs = sorted({spec["skillsDir"] for spec in pack.agents.values()})
    adds = []
    for skill, prompts in pack.skills.items():
        lacking = [d for d in dirs if not has_skill(root, d, skill)]
        if lacking:
            adds.append(skill)
            print(f"  add     {skill} (used by {', '.join(prompts)}; missing from {', '.join(lacking)})")
        else:
            print(f"  ok      {skill}")

    print("Makefile")
    include = None
    if MAKE_INCLUDE in pack.files():
        makefile = root / "Makefile"
        current = makefile.read_text(encoding="utf8") if makefile.is_file() else ""
        if re.search(rf"^-?include\s+{re.escape(MAKE_INCLUDE)}\s*$", current, re.M):
            print(f"  ok      include {MAKE_INCLUDE}")
        else:
            include = current + ("\n" if current and not current.endswith("\n") else "") + f"include {MAKE_INCLUDE}\n"
            print(f"  {'append ' if current else 'create '} include {MAKE_INCLUDE}")
    else:
        print(f"  skip    {pack.version} has no {MAKE_INCLUDE}")

    if missing:
        print(f"{missing} Dockerfile or config need(s) to fix by hand")
    if not apply:
        print("dry run: rerun with --apply to merge hooks, add skills and write the Makefile")
        return
    for path, data in merges.items():
        write_json(root / path, data)
    for skill in adds:
        run_or_fail(["npx", "--yes", "skills", "add", SKILLS_REPO, "-a", "claude-code", "antigravity-cli", "-s", skill], cwd=root)
    if include is not None:
        (root / "Makefile").write_text(include, encoding="utf8")


def record(root, staging, apply):
    """Write pack.json with the version, the engine and every pack-owned file's hash."""
    pack = Pack(staging)
    files = {}
    stale = []
    for path in pack.files():
        target = root / path
        if not target.is_file() or target.read_bytes() != pack.source(path).read_bytes():
            stale.append(path)
            continue
        files[path] = sha256(target)
    if stale:
        fail("these don't match the pack yet: run `copy` first:\n" + "\n".join(f"  {p}" for p in stale))
    data = {"version": pack.version, "engineVersion": pack.manifest.get("engineVersion"), "files": files}
    print(f"write  {PACK_JSON}: {pack.version}, engine {data['engineVersion']}, {len(files)} file(s)")
    if not apply:
        print("dry run: rerun with --apply to write")
        return
    write_json(root / PACK_JSON, data)


def env_keys(path):
    """Return the names of the keys a .env file sets to something non-empty. Values never leave this function."""
    keys = set()
    if not path.is_file():
        return keys
    for line in path.read_text(encoding="utf8").splitlines():
        match = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", line)
        if match and match.group(2).strip().strip("'\"") and not line.lstrip().startswith("#"):
            keys.add(match.group(1))
    return keys


def chores(root, apply):
    """Name the .env keys still missing, list the host sign-ins, and create the `sandcastle` label."""
    have = env_keys(root / ENV_FILE)
    for key in ENV_KEYS:
        print(f"{'ok     ' if key in have else 'missing'} {ENV_FILE}: {key}")
    print("sign in on the host, once each: `agy` (for agy), `codex login` (for Codex)")
    out = run(["gh", "label", "list", "--search", "sandcastle", "--json", "name"], cwd=root)
    if out is None:
        fail("`gh label list` failed: check `gh auth status`")
    if any(label["name"].lower() == "sandcastle" for label in json.loads(out or "[]")):
        print("ok      label sandcastle")
        return
    name, colour, description = SANDCASTLE_LABEL
    print(f"create  label {name}")
    if not apply:
        print("dry run: rerun with --apply to create the label")
        return
    result = subprocess.run(["gh", "label", "create", name, "--color", colour, "--description", description], cwd=root, capture_output=True, text=True)
    if result.returncode != 0:
        fail(f"`gh label create` failed: {result.stderr.strip()}")


def verify(root, staging):
    """Run the pack's unit tests and one dry run per agent; print each exit code and the end of its output."""
    agent_names = list(Pack(staging).agents) if staging else list(FALLBACK["agents"])
    runs = [("unit tests", ["node", "--test", ".sandcastle/lib/"])]
    runs.append((f"dry run ({DEFAULT_AGENT})", ["npm", "run", "sandcastle"]))
    runs += [(f"dry run ({a})", ["npm", "run", "sandcastle", "--", "--implementer", a]) for a in agent_names if a != DEFAULT_AGENT]
    env = dict(os.environ, SANDCASTLE_DRY_RUN="1")
    failed = 0
    for label, args in runs:
        try:
            result = subprocess.run(args, cwd=root, env=env, capture_output=True, text=True)
            code, output = result.returncode, (result.stdout + result.stderr).strip()
        except FileNotFoundError:
            code, output = 127, f"{args[0]} is not installed"
        failed += code != 0
        print(f"{'pass' if code == 0 else 'FAIL'} {label}: `{' '.join(args)}` exited {code}")
        if code != 0:
            print("\n".join("     " + line for line in output.splitlines()[-20:]))
    if failed:
        sys.exit(1)


def main(argv):
    """Parse the command line and dispatch the subcommand."""
    parser = argparse.ArgumentParser(prog="setup.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("probe")
    p = sub.add_parser("fetch")
    p.add_argument("dir")
    p.add_argument("--version")
    sub.add_parser("guard").add_argument("dir")
    p = sub.add_parser("copy")
    p.add_argument("dir")
    p.add_argument("--overwrite", action="append", default=[])
    p.add_argument("--apply", action="store_true")
    for name in ("wire", "agents", "record"):
        p = sub.add_parser(name)
        p.add_argument("dir")
        p.add_argument("--apply", action="store_true")
    sub.add_parser("chores").add_argument("--apply", action="store_true")
    sub.add_parser("verify").add_argument("dir", nargs="?")
    args = parser.parse_args(argv)
    root = repo_root()
    if args.command == "probe":
        print(json.dumps(probe(root), indent=2))
    elif args.command == "fetch":
        fetch(root, args.dir, args.version)
    elif args.command == "guard":
        guard(root, args.dir)
    elif args.command == "copy":
        copy(root, args.dir, set(args.overwrite), args.apply)
    elif args.command == "wire":
        wire(root, args.dir, args.apply)
    elif args.command == "agents":
        agents(root, args.dir, args.apply)
    elif args.command == "record":
        record(root, args.dir, args.apply)
    elif args.command == "chores":
        chores(root, args.apply)
    elif args.command == "verify":
        verify(root, args.dir)


if __name__ == "__main__":
    main(sys.argv[1:])
