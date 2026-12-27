// Tomorrow's facts for the Sandcastle loop. Project-owned: a pack update never
// overwrites this file. The shape is `lib/projectConfig.mts`.

import type { ProjectConfig } from "./lib/projectConfig.mts";

// Neither install writes a lockfile, so the worktree stays clean. `uv sync`
// fills the venv the image baked (UV_PROJECT_ENVIRONMENT, see Dockerfile) and
// fails when `pyproject.toml` changed without `uv.lock`.
const setupCommand = "npm ci && uv sync --locked";

export const config: ProjectConfig = {
  dockerStartCommand: process.platform === "darwin" ? "open -a Docker" : undefined,
  setupCommand,
  refreshDepsCommand: setupCommand,
  // What CI runs: pytest, the browser tests and a compile pass.
  checkCommand: "make check",
  imageInputFiles: [
    "package-lock.json",
    "pyproject.toml",
    "uv.lock",
    ".sandcastle/Dockerfile",
  ],
  lockfiles: ["package-lock.json", "uv.lock"],
  // pytest's and the browser tests' tree, and the loop's own `*.test.mts`.
  testFiles: [/^tests\//, /\.test\.mts$/],
  cacheMounts: [
    { name: "npm", sandboxPath: "/home/agent/.npm" },
    { name: "uv", sandboxPath: "/home/agent/.cache/uv" },
  ],
  // uv cannot hardlink across the bind mounts, so it is told to copy.
  sandboxEnv: { UV_LINK_MODE: "copy" },
  glossaryFile: "CONTEXT.md",
  codexHooksFile: ".codex/hooks.json",
};
