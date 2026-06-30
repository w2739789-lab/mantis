# Ubuntu 22.04 LTS VPS deployment

Production target: **Ubuntu 22.04 amd64** with native `timelock` encryption (no Docker required).

**Full guide:** [docs/DEPLOYMENT_AND_OPERATIONS.md](../../docs/DEPLOYMENT_AND_OPERATIONS.md)

## Quick start (fresh VPS)

```bash
sudo apt-get update
sudo apt-get install -y git python3.10 python3.10-venv python3-pip curl rsync

git clone https://github.com/w2739789-lab/mantis.git sn123_miner
cd sn123_miner
chmod +x scripts/setup_linux.sh scripts/install_systemd.sh
./scripts/setup_linux.sh
```

Edit `.env`:

```bash
nano .env
# MANTIS_HOTKEY=...
# MANTIS_DRY_RUN=false
# R2 credentials ...
```

Verify before going live:

```bash
source .venv/bin/activate
./scripts/linux_preflight.sh
python scripts/controlled_live_upload.py --confirm-hotkey "$MANTIS_HOTKEY"
python scripts/verify_public_r2.py
```

`linux_preflight.sh` merges any missing `.env` keys, runs the live env check, and verifies cache freshness.

After the data worker has populated the cache, run the competitiveness checklist:

```bash
pip install -e '.[live,linux,eval]'
./scripts/competitiveness_checklist.sh
```

This scores datalog observe + counterfactual salience and writes `artifacts/research_backlog.json`.

## systemd (recommended)

From the project directory (or after copying to `/opt`):

```bash
sudo APP_DIR=/opt/sn123_mantis_miner SERVICE_USER=ubuntu ./scripts/install_systemd.sh
sudo nano /opt/sn123_mantis_miner/.env
sudo systemctl start mantis-data-worker.service
# wait until cache is populated:
python /opt/sn123_mantis_miner/scripts/check_data_freshness.py --require-all-candles
sudo systemctl start mantis-miner.service
sudo systemctl start mantis-data-worker-health.timer mantis-miner-health.timer
```

The miner unit has `Requires=mantis-data-worker.service`, so the data worker must stay running.

Monitor:

```bash
journalctl -u mantis-data-worker.service -f
journalctl -u mantis-miner.service -f
python /opt/sn123_mantis_miner/scripts/monitor_status.py --text
```

## Docker Compose (alternative)

```bash
cp .env.example .env
# fill .env, ensure MANTIS_DRY_RUN=false for live mode
mkdir -p artifacts logs
chown -R 1000:1000 artifacts logs   # container runs as uid 1000 (mantis)
docker compose up -d --build
docker compose logs -f mantis-miner
```

Build on non-amd64 hosts with `docker compose build --platform linux/amd64`.
The data-worker service overrides the image entrypoint; the miner uses the default miner entrypoint.

## Requirements

| Item | Requirement |
|------|-------------|
| OS | Ubuntu 22.04 LTS (or compatible glibc Linux amd64) |
| Python | 3.10.x in venv |
| Architecture | x86_64 / amd64 (native timelock wheels) |
| Egress | HTTPS to Binance, Cloudflare R2, Drand |
| Secrets | Hotkey + R2 keys only — **no coldkey on VPS** |

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `No encryption backend available` | `pip install -e '.[live,linux,dev]'` on Ubuntu 22.04 amd64 |
| Binance HTTP 451 | Use VPS in allowed region or import CSV data |
| Miner starts before data worker | systemd `Requires=mantis-data-worker.service` is configured |
| Miner uploads with empty cache | Start data worker first; `MANTIS_CACHE_FRESHNESS_FAIL_HARD=true` blocks upload until cache is fresh |
| Docker permission errors | `chown -R 1000:1000 artifacts logs` (container user is uid 1000) |
| Heartbeat stale | Check `journalctl -u mantis-miner.service` |
| R2 403 on verify | Use `scripts/verify_public_r2.py` (requests UA); enable public R2 URL |

## Upgrade

```bash
cd /opt/sn123_mantis_miner
git pull
source .venv/bin/activate
pip install -e '.[live,linux]'
sudo systemctl restart mantis-data-worker.service mantis-miner.service
```
