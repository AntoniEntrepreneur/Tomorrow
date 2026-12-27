# syntax=docker/dockerfile:1
# Node 22, as in CI.
FROM node:22-bookworm

RUN apt-get update && apt-get install -y \
  git \
  curl \
  jq \
  make \
  python3 \
  && rm -rf /var/lib/apt/lists/*

# Chromium for screenshots of a visual change.
RUN apt-get update && apt-get install -y --no-install-recommends \
  chromium \
  fonts-dejavu-core \
  fonts-noto-core \
  && rm -rf /var/lib/apt/lists/*
ENV CHROME_PATH=/usr/bin/chromium

# The browser tests use Playwright's own Chromium, at the lockfile's version.
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
COPY package-lock.json /tmp/package-lock.json
RUN npx -y "playwright@$(jq -r '.packages["node_modules/playwright"].version' /tmp/package-lock.json)" \
  install --with-deps chromium \
  && chmod -R a+rX /opt/ms-playwright \
  && rm -rf /tmp/package-lock.json /root/.npm

# GitHub CLI
RUN curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
  | dd of=/usr/share/keyrings/githubcli-archive-keyring.gpg \
  && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
  | tee /etc/apt/sources.list.d/github-cli.list > /dev/null \
  && apt-get update && apt-get install -y gh \
  && rm -rf /var/lib/apt/lists/*

# Sandcastle passes the host's UID and GID, so image-built and bind-mounted
# files share an owner.
ARG AGENT_UID=1000
ARG AGENT_GID=1000
RUN groupmod -o -g $AGENT_GID node && usermod -o -u $AGENT_UID -g $AGENT_GID -d /home/agent -m -l agent node
USER ${AGENT_UID}:${AGENT_GID}

# Every agent is installed, so switching roles never rebuilds the image.
RUN curl -fsSL https://claude.ai/install.sh | bash
RUN curl -fsSL https://antigravity.google/cli/install.sh | bash
# Pinned to the host's `codex --version`: the host computes the hash that trusts
# the sandbox's git-guard hook.
RUN npm install -g --prefix /home/agent/.local @openai/codex@0.179.0 \
  && mkdir -p /home/agent/.codex/sessions

RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/home/agent/.local/bin:$PATH"

# Python 3.12, as in CI.
ENV UV_PYTHON=3.12
RUN uv python install 3.12

# Python dependencies, outside the worktree so a sandbox's setup is a top-up.
ENV UV_PROJECT_ENVIRONMENT=/home/agent/deps/venv
ENV UV_LINK_MODE=copy
WORKDIR /home/agent/deps-build
COPY --chown=${AGENT_UID}:${AGENT_GID} pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/home/agent/.cache/uv,uid=${AGENT_UID},gid=${AGENT_GID} \
  uv sync --frozen --no-install-project \
  && cd /home/agent && rm -rf deps-build

WORKDIR /home/agent
ENTRYPOINT ["sleep", "infinity"]
