# Skills

The skills in `.claude/skills/` are installed from the pack [AntoniEntrepreneur/skills](https://github.com/AntoniEntrepreneur/skills), a fork of `mattpocock/skills`, or from `mattpocock/skills` itself. `skills-lock.json` records each one's source and hash. `.claude/skills/` and `.agents/skills/` hold separate copies of most skills (a few are symlinks), and the copies can differ. `impeccable` and `resolving-merge-conflicts` are the exceptions: local to this repo, with no lock entry.

An installed skill is a copy: `npx skills update` overwrites it. So a skill change lands in the pack first, as a PR to the fork (clone at `~/Desktop/Repos/skills`), and reaches this repo through a PR that runs:

```sh
npx skills update -p -y
```

A skill local to this repo is edited here directly.
