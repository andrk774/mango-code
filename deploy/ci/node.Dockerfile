FROM node:24.23.0-alpine3.24@sha256:da569d43a16b0fb87cfd57abdbf55e8bf7175a19683ebca4328bbddb68061a4c AS node
FROM python:3.12.16-alpine3.24@sha256:c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89
COPY backend/build-requirements-lock.txt /tmp/build-requirements-lock.txt
RUN apk upgrade --no-cache && apk add --no-cache libstdc++ && pip install --no-cache-dir --require-hashes -r /tmp/build-requirements-lock.txt
# Build-only tools include a vendored setuptools copy. Leave no installer
# or bootstrap wheel in these network-isolated runtime images.
RUN python -m pip uninstall -y pip \
    && python -c "import importlib.util, shutil; p=importlib.util.find_spec('ensurepip'); p and shutil.rmtree(next(iter(p.submodule_search_locations))); assert importlib.util.find_spec('pip') is None"
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
RUN npm install --global npm@12.2.3 --ignore-scripts --no-audit --no-fund
# Enforce versions in bundled subtrees as well as direct dependencies.
COPY deploy/ci/npm-refresh.cjs /tmp/
RUN root=/usr/local/lib/node_modules/npm \
    && node /tmp/npm-refresh.cjs "$root" \
    && npm install --prefix "$root" --omit=dev --ignore-scripts --no-audit --no-fund --package-lock=false \
    && node /tmp/npm-refresh.cjs "$root" --check
COPY deploy/ci/npm-tar-compat.cjs deploy/ci/install-npm-tar-compat.cjs deploy/ci/npm-tar-compat.test.cjs /tmp/
RUN node /tmp/install-npm-tar-compat.cjs && node --test /tmp/npm-tar-compat.test.cjs
COPY deploy/ci/patch-promzard.cjs deploy/ci/prom-test.cjs /tmp/
RUN root=/usr/local/lib/node_modules/npm/node_modules/promzard \
    && node /tmp/patch-promzard.cjs "$root" \
    && node /tmp/prom-test.cjs "$root" \
    && mkdir /tmp/mango-init && cd /tmp/mango-init \
    && npm init --yes --offline --ignore-scripts \
    && node -e "require('node:assert/strict').equal(require('./package.json').name, 'mango-init')"
ENV HOME=/tmp npm_config_cache=/work/.npm npm_config_offline=true npm_config_audit=false npm_config_fund=false
