# GitHub repository guide

Repository: **https://github.com/w2739789-lab/mantis**

This document covers publishing the project to GitHub and deploying from GitHub onto a Linux VPS.

## What is in the repository

| Included | Excluded (`.gitignore`) |
|----------|-------------------------|
| Source (`src/`), scripts, tests | `.env` (secrets) |
| `.env.example` (template) | `.venv/`, `__pycache__/` |
| Deployment docs, systemd units | `artifacts/*.sqlite3`, runtime JSON/logs |
| Sample CSV data in `examples/` | `logs/` |

**Never commit** hotkeys with coldkeys, R2 secret keys, or filled `.env` files.

## CI (GitHub Actions)

On every push/PR to `main`, workflows in `.github/workflows/ci.yml` run:

1. **test** — `pytest` on Ubuntu 22.04 with `[live,dev]` extras
2. **linux-timelock-smoke** — verifies native `timelock` installs on Linux amd64

View results under the repository **Actions** tab.

## First-time push (maintainers)

If local `main` has the full project but GitHub only has an empty initial commit:

```bash
cd sn123_miner
git checkout main
git status                    # ensure .env is NOT staged
git add -A
git status                    # double-check no secrets
git commit -m "Add SN123 MANTIS miner v1.1.0 with Linux VPS deployment"
git push -u origin main
```

If histories diverged (local full tree vs remote empty README), you may need:

```bash
git push -u origin main --force-with-lease
```

Use `--force-with-lease` only when you intend to replace the remote stub with the full project.

## Deploy on VPS from GitHub

```bash
sudo apt-get update
sudo apt-get install -y git python3.10 python3.10-venv python3-pip curl rsync

git clone https://github.com/w2739789-lab/mantis.git /opt/sn123_mantis_miner
cd /opt/sn123_mantis_miner
chmod +x scripts/setup_linux.sh scripts/install_systemd.sh
./scripts/setup_linux.sh

cp .env.example .env
nano .env                     # hotkey + R2 credentials only — no coldkey

source .venv/bin/activate
./scripts/linux_preflight.sh
sudo APP_DIR=$(pwd) SERVICE_USER=$USER ./scripts/install_systemd.sh
sudo systemctl start mantis-data-worker.service
python scripts/check_data_freshness.py --require-all-candles
sudo systemctl start mantis-miner.service
```

Full operations guide: [DEPLOYMENT_AND_OPERATIONS.md](DEPLOYMENT_AND_OPERATIONS.md)

## Updating a running VPS

```bash
cd /opt/sn123_mantis_miner
git pull
source .venv/bin/activate
pip install -e '.[live,linux]'
python scripts/configure_linux_env.py --force
sudo systemctl restart mantis-data-worker.service mantis-miner.service
```

## Private repository (recommended)

Mining repos contain deployment logic and often reference real hotkeys in local `.env`. Keep the repo **private** and restrict collaborators. Use GitHub **Secrets** only for optional CI automation — production mining secrets belong in the VPS `.env`, not in GitHub Actions secrets unless you add a dedicated deploy workflow later.

## Verify before push

```bash
source .venv/bin/activate
pytest -q
python -m compileall -q src scripts
git status                    # .env must not appear
grep -r "AWS_SECRET\|SECRET_ACCESS" --include='*.py' --include='*.md' .  # should find only .env.example placeholders
```
