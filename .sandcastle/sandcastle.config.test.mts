// Unit tests for this project's Sandcastle configuration. Project-owned, like
// the config it tests.

import { test } from "node:test";
import assert from "node:assert/strict";

import { config } from "./sandcastle.config.mts";

test("Docker startup command matches the host platform", () => {
  assert.equal(config.dockerStartCommand, process.platform === "darwin" ? "open -a Docker" : undefined);
});

test("the sandbox's check is the one CI runs", () => {
  assert.equal(config.checkCommand, "make check");
});

test("setup installs from the lockfiles without rewriting them", () => {
  assert.equal(config.setupCommand, "npm ci && uv sync --locked");
});
