# GameForge isolated build & QA sandbox.
# Runs untrusted/generated game code: type-checking, unit tests, Vite builds and Playwright playtests.
# Workers start one short-lived container per task with --network none, CPU/memory/PID limits,
# all capabilities dropped and no-new-privileges.
FROM mcr.microsoft.com/playwright:v1.64.0-noble

ENV PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 \
    NODE_ENV=development \
    GAMEFORGE_DEPS=/opt/deps \
    npm_config_update_notifier=false

WORKDIR /opt/deps
COPY package.json ./
RUN npm install --no-audit --no-fund && npm cache clean --force \
 && mkdir -p /work && chown pwuser:pwuser /work

USER pwuser
WORKDIR /work
CMD ["bash"]
