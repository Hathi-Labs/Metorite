# The dev container of Metorite (task 5638, DEVX-LOCAL-2). docs/local_first.md
# section 7 owns it. It holds the tools that scripts/dev_up.sh needs: uv, Node
# 22, git, bash, curl, the psql client, the Docker CLI and the Playwright
# Chromium of the proof robot. Postgres and Redis do not run in it. They run as
# sibling containers on the Docker of your machine, through the mounted socket.
# Fence: tests/unit/test_dev_up.py (TestDevContainer).
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq ca-certificates curl gnupg git bash lsb-release unzip build-essential \
      python3 python3-venv procps iproute2 net-tools >/dev/null \
 && install -d /usr/share/keyrings /etc/apt/keyrings \
 && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor -o /usr/share/keyrings/pgdg.gpg \
 && echo "deb [signed-by=/usr/share/keyrings/pgdg.gpg] http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
 && curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" > /etc/apt/sources.list.d/docker.list \
 && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - >/dev/null \
 && apt-get install -y -qq postgresql-client-16 nodejs docker-ce-cli >/dev/null \
 && rm -rf /var/lib/apt/lists/*

# uv, from the official image. The gateway and the model router need it.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

# The same Playwright version as workbench/control_plane/package-lock.json.
# The browsers live in one shared folder, so any user finds them.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN npx -y playwright@1.60.0 install --with-deps chromium >/dev/null \
 && chmod -R a+rX /ms-playwright \
 && rm -rf /var/lib/apt/lists/* /root/.npm

# dev_up.sh talks to Postgres and Redis on the host Docker (DEVX-LOCAL-2).
ENV DEV_UP_IN_CONTAINER=1 \
    DEV_UP_DB_HOST=host.docker.internal \
    DEV_UP_BIND=127.0.0.1 \
    DEV_UP_SLOT=40 \
    DEV_MODEL_KEY_FILE=/root/.metorite/secrets/llm.env \
    UV_LINK_MODE=copy
WORKDIR /workspaces/Metorite
CMD ["sleep", "infinity"]
