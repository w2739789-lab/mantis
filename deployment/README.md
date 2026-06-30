# Deployment

Production target: **Ubuntu 22.04 LTS amd64 VPS**.

**Full guide:** [docs/DEPLOYMENT_AND_OPERATIONS.md](../docs/DEPLOYMENT_AND_OPERATIONS.md)

## Architecture

```text
mantis-data-worker  -> keeps artifacts/mantis_data.sqlite3 fresh
mantis-miner        -> builds/encrypts/uploads payloads from that cache
```

## Quick install

```bash
./scripts/setup_linux.sh
nano .env
./scripts/linux_preflight.sh
sudo APP_DIR=$(pwd) SERVICE_USER=$USER ./scripts/install_systemd.sh
```

## systemd units

Templates live in `deployment/systemd/*.service.in`. `install_systemd.sh` renders them with `@APP_DIR@` and `@SERVICE_USER@`.

| Unit | Purpose |
|------|---------|
| `mantis-data-worker.service` | Live Binance ingest |
| `mantis-miner.service` | Encrypt + upload loop |
| `*-health.timer` | Minute heartbeat checks |

Start data worker before miner. See [systemd deployment](../docs/DEPLOYMENT_AND_OPERATIONS.md#systemd-deployment-247).

## Runbooks

- [UBUNTU_22_04_VPS.md](runbooks/UBUNTU_22_04_VPS.md) — VPS quick start and troubleshooting
- [STAGE11_PRODUCTION_REHEARSAL.md](runbooks/STAGE11_PRODUCTION_REHEARSAL.md) — guarded upload rehearsal

## Docker Compose

```bash
cp .env.example .env
mkdir -p artifacts logs && chown -R 1000:1000 artifacts logs
docker compose up -d --build
```

Images use `linux/amd64`. On non-amd64 hosts: `docker compose build --platform linux/amd64`.
