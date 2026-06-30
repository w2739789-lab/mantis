# SN123 MANTIS Miner

Production miner for **Subnet 123 (MANTIS)**. Builds causal model embeddings from live market data, encrypts V2 payloads with native `timelock`, and uploads to Cloudflare R2 at a public URL keyed by your hotkey.

**Production target:** Ubuntu 22.04 LTS **amd64** VPS with native encryption (no Docker required).

## Documentation

| Guide | Description |
|-------|-------------|
| **[Deployment & Operations](docs/DEPLOYMENT_AND_OPERATIONS.md)** | **Start here** — install, configure, deploy, operate, evaluate |
| **[GitHub guide](docs/GITHUB.md)** | Clone, push, CI, and VPS deploy from GitHub |
| [Ubuntu 22.04 VPS runbook](deployment/runbooks/UBUNTU_22_04_VPS.md) | Condensed VPS quick start |
| [Deployment overview](deployment/README.md) | Architecture and systemd summary |

## Quick start (Ubuntu 22.04 VPS)

```bash
sudo apt-get update
sudo apt-get install -y git python3.10 python3.10-venv python3-pip curl rsync
git clone https://github.com/w2739789-lab/mantis.git sn123_miner && cd sn123_miner
chmod +x scripts/setup_linux.sh scripts/install_systemd.sh
./scripts/setup_linux.sh
```

Edit `.env` with your hotkey and R2 credentials, then:

```bash
source .venv/bin/activate
./scripts/linux_preflight.sh
python scripts/controlled_live_upload.py --confirm-hotkey "$MANTIS_HOTKEY"
```

**24/7 with systemd:**

```bash
sudo APP_DIR=$(pwd) SERVICE_USER=$USER ./scripts/install_systemd.sh
sudo systemctl start mantis-data-worker.service
# wait for fresh cache, then:
sudo systemctl start mantis-miner.service
journalctl -u mantis-miner.service -f
```

See [docs/DEPLOYMENT_AND_OPERATIONS.md](docs/DEPLOYMENT_AND_OPERATIONS.md) for the full sequence.

## Architecture

```text
mantis-data-worker  →  artifacts/mantis_data.sqlite3  →  mantis-miner  →  R2 (hotkey object)
```

Two processes: a data worker keeps the causal cache fresh; the miner reads it, encrypts, and uploads each cycle.

## Configuration essentials

```text
MANTIS_HOTKEY=<registered SN123 hotkey>
MANTIS_R2_PUBLIC_URL=https://<public-r2-host>/<hotkey>
MANTIS_DRY_RUN=false                    # only after preflight passes
MANTIS_USE_DATA_MODELS=true
MANTIS_USE_ALPHA_MODELS=false           # enable only after gate + replay prove uplift
```

Do **not** put a coldkey on the VPS. Full variable reference: `.env.example` and [Configuration](docs/DEPLOYMENT_AND_OPERATIONS.md#configuration).

## Makefile

```bash
make setup            # ./scripts/setup_linux.sh
make preflight        # linux preflight checks
make competitiveness  # full salience + backlog (needs [eval] on VPS)
make test             # pytest
```

## Competitiveness

Valid uploads alone do not guarantee rewards. On the VPS after the data worker has populated a fresh cache:

```bash
pip install -e '.[live,linux,eval]'
./scripts/competitiveness_checklist.sh
./scripts/promote_competitive_profile.sh   # alpha gate — enable alpha only if approved
```

Details: [Competitiveness & evaluation](docs/DEPLOYMENT_AND_OPERATIONS.md#competitiveness--evaluation).

## Development

```bash
pytest -q
python -m compileall -q src scripts
python scripts/production_env_check.py --text --skip-deps
```

macOS can run tests and dry-run logic, but **live mining and native encryption require Linux amd64**.

## License

See repository license file if present.
