# SN123 MANTIS Miner — Deployment & Operations Guide

This guide covers installing, deploying, and operating the SN123 / MANTIS miner on a production Linux VPS. It is the canonical reference for day-to-day operations.

**Production target:** Ubuntu 22.04 LTS **amd64** with native `timelock` encryption.

---

## Table of contents

1. [What this miner does](#what-this-miner-does)
2. [Architecture](#architecture)
3. [Requirements](#requirements)
4. [Installation](#installation)
5. [Configuration](#configuration)
6. [Preflight checks](#preflight-checks)
7. [Going live](#going-live)
8. [systemd deployment (24/7)](#systemd-deployment-247)
9. [Docker Compose (alternative)](#docker-compose-alternative)
10. [Day-to-day operations](#day-to-day-operations)
11. [Competitiveness & evaluation](#competitiveness--evaluation)
12. [Alpha model deployment](#alpha-model-deployment)
13. [Upgrades](#upgrades)
14. [Troubleshooting](#troubleshooting)
15. [Security](#security)
16. [Quick reference](#quick-reference)

---

## What this miner does

MANTIS (Subnet 123) requires miners to publish **encrypted V2 payloads** to a Cloudflare R2 object whose key is exactly the miner **hotkey**. Validators score those payloads against challenge-specific loss functions.

This package:

- Ingests live market and funding data into a causal SQLite cache
- Builds data-driven (and optionally alpha) model embeddings each cycle
- Encrypts payloads with native `timelock` (Drand-based)
- Uploads to R2 and verifies the public URL
- Provides evaluation tools aligned with validator salience scoring

---

## Architecture

Two cooperating processes share `artifacts/mantis_data.sqlite3`:

```text
┌─────────────────────────┐     ┌─────────────────────────┐
│  mantis-data-worker     │     │  mantis-miner           │
│  (run_data_worker.py)   │────▶│  (main --loop --live)   │
│                         │     │                         │
│  Binance → SQLite cache │     │  cache → encrypt → R2   │
└─────────────────────────┘     └─────────────────────────┘
         │                                    │
         ▼                                    ▼
  artifacts/mantis_data.sqlite3      artifacts/encrypted_payload.json
  artifacts/data_worker_heartbeat.json   logs/mantis_miner.jsonl
```

**Start order:** data worker first, then miner. The miner refuses to upload when the cache is empty or stale (`MANTIS_CACHE_FRESHNESS_FAIL_HARD=true` on Linux production).

---

## Requirements

| Item | Requirement |
|------|-------------|
| OS | Ubuntu 22.04 LTS (or compatible glibc Linux **amd64**) |
| CPU arch | x86_64 / amd64 (native `timelock` wheels) |
| Python | 3.10+ in a virtualenv |
| Network | HTTPS egress to Binance, Cloudflare R2, Drand |
| Credentials | Registered **hotkey** + R2 keys — **no coldkey on VPS** |
| Storage | ~1 GB for cache, logs, and datalog evaluation artifacts |

**Not supported for production:** macOS (development only), ARM without Docker amd64 emulation.

---

## Installation

### Option A — Linux VPS (recommended)

On a fresh Ubuntu 22.04 VPS:

```bash
sudo apt-get update
sudo apt-get install -y git python3.10 python3.10-venv python3-pip curl rsync ca-certificates

git clone https://github.com/w2739789-lab/mantis.git sn123_miner
cd sn123_miner
chmod +x scripts/setup_linux.sh scripts/install_systemd.sh
./scripts/setup_linux.sh
```

`setup_linux.sh` will:

- Verify Linux amd64 and Python ≥ 3.10
- Create `.venv` and install `pip install -e '.[live,linux,dev]'`
- Create `artifacts/` and `logs/`
- Copy `.env.example` → `.env` if missing
- Merge new keys from `.env.example` and apply Linux production defaults

Activate the environment for all subsequent commands:

```bash
source .venv/bin/activate
```

### Option B — Makefile shortcuts

```bash
make setup      # same as ./scripts/setup_linux.sh
make test       # run pytest
make preflight  # linux_preflight.sh
```

### pip extras

| Extra | Purpose |
|-------|---------|
| `live` | R2 upload, timelock encryption, live loop |
| `linux` | Native timelock wheels (amd64) |
| `dev` | pytest and development tools |
| `eval` | Datalog replay (torch, sklearn, validator checkout) |

Install evaluation dependencies when running competitiveness checks:

```bash
pip install -e '.[live,linux,eval]'
```

---

## Configuration

Edit `.env` after setup. Copy from `.env.example` if needed:

```bash
cp .env.example .env
nano .env
```

### Required for live mining

```text
MANTIS_HOTKEY=<your registered SN123 hotkey>
MANTIS_OWNER_HPKE_PUBLIC_KEY_HEX=<validator HPKE public key from MANTIS config>
MANTIS_DRY_RUN=false

# Public URL committed on-chain — must be exactly https://<r2-host>/<hotkey>
MANTIS_R2_PUBLIC_URL=https://<public-r2-host>/<hotkey>

# R2 S3-compatible API credentials
MANTIS_R2_BUCKET_NAME=<bucket>
MANTIS_R2_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
AWS_ACCESS_KEY_ID=<r2 access key>
AWS_SECRET_ACCESS_KEY=<r2 secret key>
AWS_DEFAULT_REGION=auto
```

### Model defaults (safe for first deploy)

```text
MANTIS_USE_DATA_MODELS=true
MANTIS_USE_ALPHA_MODELS=false          # keep off until gate + replay prove uplift
MANTIS_ALPHA_REQUIRE_GATE=false
MANTIS_BASELINE_AMPLITUDE=0.12
```

### Cache freshness (Linux production defaults)

`configure_linux_env.py` sets these automatically:

```text
MANTIS_CACHE_FRESHNESS_FAIL_HARD=true
MANTIS_CACHE_FRESHNESS_CHECK_IN_DRY_RUN=false
MANTIS_LOG_CONSOLE=false
```

The miner blocks uploads when candle data is too old or missing symbols.

### Data worker tuning

Key variables (defaults in `.env.example`):

| Variable | Default | Meaning |
|----------|---------|---------|
| `MANTIS_DATA_FEED_INTERVAL_SECONDS` | 60 | Poll interval |
| `MANTIS_DATA_FEED_LOOKBACK_MINUTES` | 720 | Candle history to retain |
| `MANTIS_DATA_FEED_CANDLE_SOURCE` | futures | Binance futures klines |
| `MANTIS_DATA_CACHE_PATH` | `artifacts/mantis_data.sqlite3` | Shared cache file |

Re-apply Linux defaults after editing `.env`:

```bash
python scripts/configure_linux_env.py --force
```

---

## Preflight checks

Run these **before** enabling live uploads.

### 1. Environment and DNS

```bash
source .venv/bin/activate
python scripts/production_env_check.py --text --check-dns
```

Strict live readiness (includes dependency and cache checks):

```bash
python scripts/production_env_check.py --live --text --check-dns --require-data-cache
```

### 2. Full Linux preflight

Runs env merge, production check, and cache freshness:

```bash
./scripts/linux_preflight.sh
```

If the cache is empty, populate it first (see [Data worker](#data-worker) below).

### 3. Unit tests (optional, recommended after upgrades)

```bash
pytest -q
python -m compileall -q src scripts
```

---

## Going live

Follow this sequence on first deploy:

### Step 1 — Populate the data cache

One-shot ingest (good for testing):

```bash
python scripts/update_data_once.py
python scripts/report_data_coverage.py --out artifacts/data_coverage.json
python scripts/check_data_freshness.py --require-all-candles
```

### Step 2 — Rehearse without uploading

```bash
python scripts/rehearse_production_deployment.py \
  --feature-diagnostics \
  --out artifacts/stage11_rehearsal_report.json
```

This validates env, payload generation, data coverage, heartbeats, and alpha-gate preview. It does **not** upload.

### Step 3 — Controlled one-shot live upload

Requires explicit hotkey confirmation:

```bash
python scripts/controlled_live_upload.py --confirm-hotkey "$MANTIS_HOTKEY"
python scripts/verify_public_r2.py
python scripts/check_health.py
```

### Step 4 — Enable continuous mining

See [systemd deployment](#systemd-deployment-247) or run manually:

```bash
# Terminal 1 — data worker
python scripts/run_data_worker.py

# Terminal 2 — miner (after cache is fresh)
python -m sn123_mantis_miner.main --loop --live --data-models
```

---

## systemd deployment (24/7)

### Install units

From the project directory (in-place install):

```bash
sudo APP_DIR=$(pwd) SERVICE_USER=$USER ./scripts/install_systemd.sh
```

Or copy to `/opt` (recommended for production):

```bash
sudo APP_DIR=/opt/sn123_mantis_miner SERVICE_USER=ubuntu ./scripts/install_systemd.sh
sudo nano /opt/sn123_mantis_miner/.env
```

Units installed:

| Unit | Role |
|------|------|
| `mantis-data-worker.service` | Continuous Binance ingest |
| `mantis-miner.service` | Encrypt + upload loop (requires data worker) |
| `mantis-data-worker-health.timer` | Minute heartbeat check for data worker |
| `mantis-miner-health.timer` | Minute heartbeat check for miner |

### Start services (correct order)

```bash
sudo systemctl start mantis-data-worker.service
sudo systemctl start mantis-data-worker-health.timer

# Wait until cache is populated:
python scripts/check_data_freshness.py --require-all-candles

sudo systemctl start mantis-miner.service
sudo systemctl start mantis-miner-health.timer
```

### Monitor

```bash
journalctl -u mantis-data-worker.service -f
journalctl -u mantis-miner.service -f
python scripts/monitor_status.py --text
```

### Stop / restart

```bash
sudo systemctl stop mantis-miner.service
sudo systemctl stop mantis-data-worker.service

sudo systemctl restart mantis-data-worker.service mantis-miner.service
```

### Service status

```bash
sudo systemctl status mantis-data-worker.service mantis-miner.service
```

---

## Docker Compose (alternative)

Use Docker when you prefer containerized deployment over systemd. Images target `linux/amd64`.

```bash
cp .env.example .env
# Edit .env — set MANTIS_DRY_RUN=false for live mode
mkdir -p artifacts logs
chown -R 1000:1000 artifacts logs   # container runs as uid 1000

docker compose up -d --build
docker compose logs -f mantis-miner mantis-data-worker
```

On non-amd64 build hosts:

```bash
docker compose build --platform linux/amd64
```

The miner service waits for the data-worker healthcheck before starting.

Makefile shortcuts:

```bash
make docker-up
make docker-logs
```

---

## Day-to-day operations

### Status and health

```bash
python scripts/monitor_status.py --text
python scripts/check_health.py
python scripts/check_data_worker_health.py
python scripts/check_data_freshness.py
```

### Logs

| File | Contents |
|------|----------|
| `logs/mantis_miner.jsonl` | Miner cycles (`cycle_complete`, upload results) |
| `logs/mantis_data_worker.jsonl` | Data ingest events |
| `artifacts/heartbeat.json` | Last miner cycle snapshot |
| `artifacts/data_worker_heartbeat.json` | Last data-worker snapshot |
| `artifacts/operational_status.json` | Combined status |
| `artifacts/alerts.jsonl` | Alert history |

```bash
tail -f logs/mantis_miner.jsonl
```

Relevant `.env` keys: `MANTIS_LOG_DIR`, `MANTIS_LOG_LEVEL`, `MANTIS_JSON_LOGS`, `MANTIS_ALERT_WEBHOOK_URL`.

### Data worker

Long-running (foreground):

```bash
python scripts/run_data_worker.py
```

One-shot update:

```bash
python scripts/update_data_once.py
```

Coverage report:

```bash
python scripts/report_data_coverage.py --text
```

### Miner CLI

```bash
# One dry-run cycle (writes encrypted JSON locally)
python -m sn123_mantis_miner.main --once --dry-run --data-models

# One live upload cycle
python -m sn123_mantis_miner.main --once --live --data-models

# Continuous live loop (same as systemd ExecStart)
python -m sn123_mantis_miner.main --loop --live --data-models
```

### Payload validation

```bash
python scripts/validate_payload.py
python scripts/validate_encrypted_payload.py
python scripts/generate_encrypted_payload.py   # dry-run encrypt only
```

### R2 verification

```bash
python scripts/verify_public_r2.py
python scripts/check_r2_commit_url.py
```

---

## Competitiveness & evaluation

Mining valid payloads is necessary but not sufficient for rewards. Use these tools to measure validator-aligned performance.

### Full checklist (VPS)

```bash
pip install -e '.[live,linux,eval]'
./scripts/competitiveness_checklist.sh
```

This runs (8 steps):

1. Production env check
2. Data worker health + cache freshness
3. Eval dependency install
4. Datalog observe (baseline salience)
5. Counterfactual replays (data + alpha models)
6. Research backlog generation
7. Local causal backtests
8. Competitive readiness score

Outputs:

| Artifact | Purpose |
|----------|---------|
| `artifacts/datalog_replay_report.json` | Observed salience for your hotkey |
| `artifacts/datalog_replay_data.json` | Data-model counterfactual delta |
| `artifacts/datalog_replay_alpha.json` | Alpha-model counterfactual delta |
| `artifacts/research_backlog.json` | Lane-by-lane priorities |
| `artifacts/competitive_readiness.json` | 0–100 readiness score |

Regenerate backlog only:

```bash
python scripts/generate_research_backlog.py --text
# or: make backlog
```

### Competitive readiness score

```bash
python scripts/competitive_readiness_check.py --run-backtests --text
```

Target: `competitive: true` and score ≥ 70 before treating the deployment as reward-competitive.

### Datalog replay (manual)

```bash
python scripts/run_datalog_replay.py --download --inspect-only

python scripts/run_datalog_replay.py \
  --download --mode observe --hotkey "$MANTIS_HOTKEY"

python scripts/run_datalog_replay.py \
  --download --mode counterfactual \
  --model-mode data --overlay-samples 96 \
  --hotkey "$MANTIS_HOTKEY" \
  --out artifacts/datalog_replay_data.json
```

Environment:

- `MANTIS_DATALOG_PATH` — local datalog SQLite (default `artifacts/datalog.db`)
- `MANTIS_VALIDATOR_ROOT` — MANTIS validator checkout (auto-cloned to `artifacts/mantis_validator`)

### Local backtests

```bash
python scripts/run_backtest.py --model-mode data --out artifacts/backtests/data_baseline.json
python scripts/run_backtest.py --model-mode alpha --out artifacts/backtests/alpha_candidate.json
```

---

## Alpha model deployment

Alpha models cover ~71% of emission weight. **Keep alpha off** until local backtests and datalog counterfactuals show positive uplift.

### Safe defaults

```text
MANTIS_USE_ALPHA_MODELS=false
MANTIS_ALPHA_REQUIRE_GATE=false
```

### Promotion workflow

```bash
./scripts/promote_competitive_profile.sh
```

This runs data baseline backtest → alpha candidate backtest → lane promotion gate → readiness score.

Manual gate write:

```bash
python scripts/write_lane_alpha_gate.py \
  --baseline artifacts/backtests/data_baseline.json \
  --candidate artifacts/backtests/alpha_candidate.json \
  --out artifacts/alpha_deployment_gate.json
```

Preview before enabling:

```bash
python scripts/preview_alpha_deployment_plan.py --use-alpha --require-gate
```

### Enable alpha live (only after approved gate + positive replay)

```text
MANTIS_USE_ALPHA_MODELS=true
MANTIS_ALPHA_REQUIRE_GATE=true
MANTIS_ALPHA_ENABLED_LANES=auto
```

Restart the miner:

```bash
sudo systemctl restart mantis-miner.service
```

### Rollback

```bash
python scripts/rollback_alpha_gate.py --reason "rollback after negative replay"
```

Set `MANTIS_USE_ALPHA_MODELS=false` and restart.

---

## Upgrades

```bash
cd /opt/sn123_mantis_miner   # or your APP_DIR
git pull
source .venv/bin/activate
pip install -e '.[live,linux]'
python scripts/configure_linux_env.py --force
pytest -q                      # optional
sudo systemctl restart mantis-data-worker.service mantis-miner.service
```

After upgrade, verify:

```bash
python scripts/production_env_check.py --live --text
python scripts/check_health.py
```

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `No encryption backend available` | Missing `[linux]` extra or wrong arch | `pip install -e '.[live,linux]'` on Ubuntu amd64 |
| `setup_linux.sh requires Linux` | Running on macOS | Use Ubuntu 22.04 VPS for production |
| Binance HTTP 451 | Geo-restricted VPS region | VPS in allowed region, or `import_market_csv.py` / `import_funding_csv.py` |
| Miner won't upload | Empty/stale cache | Start data worker; wait for `check_data_freshness.py --require-all-candles` |
| `linux_preflight.sh` exits 2 | Cache not fresh | `systemctl start mantis-data-worker.service` and wait |
| R2 403 on verify | Public URL or permissions | Check `MANTIS_R2_PUBLIC_URL`; run `verify_public_r2.py` |
| Heartbeat stale | Service crashed or hung | `journalctl -u mantis-miner.service -n 100` |
| Alpha not activating | No approved gate | Run `promote_competitive_profile.sh`; check gate `approved: true` |
| Backtest `evaluation_times: 0` | Shallow cache | Let data worker run longer; adaptive backtests need ≥ ~4 eval windows |
| Docker permission errors | Wrong volume ownership | `chown -R 1000:1000 artifacts logs` |
| Repeated identical signals | Stale/frozen cache | Ensure data worker is running with fresh Binance data |

### Useful diagnostic commands

```bash
python scripts/inspect_data_cache.py
python scripts/run_feature_diagnostics.py
python scripts/check_baseline_variance.py
python scripts/preview_data_driven_signals.py
python scripts/preview_alpha_signals.py
```

---

## Security

- **Never** place a Bittensor coldkey on the mining VPS. Only the hotkey and R2 credentials belong here.
- Restrict `.env` permissions: `chmod 600 .env`
- Use R2 API tokens scoped to the mining bucket only.
- Keep `MANTIS_DRY_RUN=true` until preflight and controlled upload succeed.
- Enable alpha only through the gated promotion workflow after measured uplift.

---

## Quick reference

### Essential scripts

| Script | Purpose |
|--------|---------|
| `setup_linux.sh` | First-time install |
| `linux_preflight.sh` | Pre-live validation |
| `install_systemd.sh` | Install systemd units |
| `controlled_live_upload.py` | One confirmed live upload |
| `competitiveness_checklist.sh` | Full evaluation pipeline |
| `promote_competitive_profile.sh` | Backtest + alpha gate |
| `monitor_status.py` | Human-readable status |

### Makefile targets

```bash
make setup            # install
make test             # pytest
make preflight        # linux preflight
make competitiveness  # full checklist
make backlog          # research backlog only
make docker-up        # docker compose up
make docker-logs      # tail container logs
```

### Related docs

- [Ubuntu 22.04 VPS runbook](../deployment/runbooks/UBUNTU_22_04_VPS.md) — condensed VPS quick start
- [Stage 11 production rehearsal](../deployment/runbooks/STAGE11_PRODUCTION_REHEARSAL.md) — guarded upload workflow details
- [deployment/README.md](../deployment/README.md) — architecture and systemd overview
