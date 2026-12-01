# Third-party components

Mango Code composes upstream software without changing Gitea's core. Preserve upstream copyright and license notices in all redistributed images and dependency packages.

| Component | License | Upstream license |
| --- | --- | --- |
| Gitea | MIT | https://github.com/go-gitea/gitea/blob/main/LICENSE |
| PostgreSQL | PostgreSQL License | https://www.postgresql.org/about/licence/ |
| Caddy | Apache-2.0 | https://github.com/caddyserver/caddy/blob/master/LICENSE |
| Python | PSF License | https://docs.python.org/3/license.html |
| FastAPI | MIT | https://github.com/fastapi/fastapi/blob/master/LICENSE |
| React | MIT | https://github.com/facebook/react/blob/main/LICENSE |
| TypeScript | Apache-2.0 | https://github.com/microsoft/TypeScript/blob/main/LICENSE.txt |
| cryptography | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography/blob/main/LICENSE |

Dependency lock files specify the actual packages. Their installed distributions retain license files; container base distributions also have separate notices. This table is not a complete transitive dependency license inventory. Before binary redistribution, generate an SBOM/license inventory from the exact locked build and retain upstream NOTICE files.
