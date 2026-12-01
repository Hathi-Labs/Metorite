# The image that each containerised agent lane runs in (task 4557).
# docs/lane_containers.md owns how to build and run it.
#
# NO SECRET IN THIS IMAGE. lane.sh builds it with NO context
# (`docker build - < Dockerfile`), so no file from the repo or from a home
# folder can reach a layer. Never add a COPY or ADD from disk here. The
# sign-ins (Claude, the Metorite MCP, gh) are bind mounts at `docker run`.
# Fence: tests/unit/test_lane_container.py.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq \
 && apt-get install -y -qq ca-certificates curl gnupg git bash lsb-release unzip jq tini less procps >/dev/null \
 && install -d /usr/share/keyrings /etc/apt/keyrings \
 && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --dearmor -o /usr/share/keyrings/pgdg.gpg \
 && echo "deb [signed-by=/usr/share/keyrings/pgdg.gpg] http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
 && curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" > /etc/apt/sources.list.d/docker.list \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /usr/share/keyrings/githubcli.gpg \
 && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list \
 && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - >/dev/null \
 && apt-get install -y -qq postgresql-client-16 nodejs docker-ce-cli gh >/dev/null \
 && rm -rf /var/lib/apt/lists/*

# uv and Python 3.12 live outside HOME, because lane.sh mounts parts of HOME.
ARG UV_VERSION=0.13.9
ENV UV_INSTALL_DIR=/usr/local/bin UV_PYTHON_INSTALL_DIR=/opt/uv-python UV_PYTHON=3.12
RUN curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" | env UV_NO_MODIFY_PATH=1 sh >/dev/null \
 && uv python install 3.12 >/dev/null \
 && chmod -R a+rX /opt/uv-python

# The Claude Code CLI, pinned. lane.sh passes the host's version.
ARG CLAUDE_CODE_VERSION=2.1.333
RUN npm install -g --silent "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" >/dev/null \
 && npm cache clean --force >/dev/null 2>&1

# The lane runs as the host user, so the mounted worktree and sign-in keep
# their owner. lane.sh passes `id -u`, `id -g`, the name and the docker gid.
ARG LANE_USER
ARG LANE_UID
ARG LANE_GID
ARG DOCKER_GID
RUN test -n "$LANE_USER" && test -n "$LANE_UID" && test -n "$LANE_GID" && test -n "$DOCKER_GID"
RUN if id -u ubuntu >/dev/null 2>&1; then userdel -r ubuntu; fi \
 && groupadd -g "$LANE_GID" "$LANE_USER" \
 && (getent group "$DOCKER_GID" >/dev/null || groupadd -g "$DOCKER_GID" dockerhost) \
 && useradd -m -u "$LANE_UID" -g "$LANE_GID" -G "$(getent group "$DOCKER_GID" | cut -d: -f1)" -s /bin/bash "$LANE_USER"
USER ${LANE_USER}
ENV HOME=/home/${LANE_USER} \
    PATH=/home/${LANE_USER}/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    DISABLE_AUTOUPDATER=1 \
    METORITE_LANE_CONTAINER=1
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["bash"]
