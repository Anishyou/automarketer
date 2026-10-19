# AutoMarketer

Give it a website URL: it learns the brand, generates social posts and short videos, gets a
human's approval, publishes on a schedule and learns from the results. Requirements,
architecture and backlog: [docs/PRODUCT.md](docs/PRODUCT.md). Agent instructions: [CLAUDE.md](CLAUDE.md).

## Get started

Needs uv, Node 24 + pnpm, make and Docker (on Windows, run from Git Bash).

```bash
make setup
docker compose up -d postgres minio && make migrate
make lint typecheck test build
```

Dev servers: `PORT=5110 make dev-api`, `PORT=5111 make dev-web`, `make dev-worker`.
Design prototype: `docker compose up web` → http://localhost:5111/prototype.
