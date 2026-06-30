# Stage 11 Production Deployment Rehearsal

This runbook moves the project from local research to a guarded VPS deployment.
It is designed to prevent the most common MANTIS zero-weight failures:
invalid `.env`, wrong R2 object key, stale data worker, stale alpha gate, missing
live dependencies, or a payload that cannot be fetched publicly.

## 0. Install on VPS

```bash
sudo apt-get update
sudo apt-get install -y python3.10 python3.10-venv git
cd /opt
sudo git clone https://github.com/w2739789-lab/mantis.git sn123_mantis_miner
sudo chown -R "$USER":"$USER" /opt/sn123_mantis_miner
cd /opt/sn123_mantis_miner
python3.10 -m venv .venv
source .venv/bin/activate
pip install -e '.[live,linux,dev]'
```

Do not place your coldkey on this VPS. The miner server only needs the registered
hotkey string, R2 credentials, and the public owner HPKE key.

## 1. Configure `.env`

```bash
cp .env.example .env
nano .env
```

Required fields:

```text
MANTIS_HOTKEY=<registered SN123 hotkey>
MANTIS_OWNER_HPKE_PUBLIC_KEY_HEX=<official MANTIS owner public key>
MANTIS_R2_PUBLIC_URL=https://<public-r2-host>/<hotkey>
MANTIS_R2_BUCKET_NAME=<bucket>
MANTIS_R2_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
AWS_ACCESS_KEY_ID=<r2 token access key>
AWS_SECRET_ACCESS_KEY=<r2 token secret>
```

The public URL path must be exactly one segment and that segment must equal the
hotkey. Do not use `/folder/<hotkey>` or `/payload.json`.

## 2. Local production env check

```bash
python scripts/production_env_check.py --text --check-dns
python scripts/production_env_check.py --live --require-data-cache --text
```

The first command can pass before the data cache exists. The second command is
the stricter live-upload preflight after data-worker setup.

## 3. Start or rehearse data ingestion

One-time update:

```bash
python scripts/update_data_once.py
python scripts/report_data_coverage.py --out artifacts/data_coverage.json
python scripts/check_data_freshness.py
```

Long-running worker:

```bash
python scripts/run_data_worker.py
python scripts/check_data_worker_health.py
```

For systemd:

```bash
sudo ./scripts/install_systemd.sh
sudo systemctl enable --now mantis-data-worker.service
sudo systemctl status mantis-data-worker.service
```

## 4. Dry-run encrypted payload rehearsal

```bash
python scripts/rehearse_production_deployment.py \
  --feature-diagnostics \
  --out artifacts/stage11_rehearsal_report.json
```

This is non-destructive. It writes a local encrypted payload and validates the
same assembly/encryption/freshness path used by live mode.

## 5. R2 public fetch check

After a dry-run file looks valid and R2 credentials are configured, perform a
single controlled upload, then verify the public R2 object:

```bash
python scripts/controlled_live_upload.py --confirm-hotkey "$MANTIS_HOTKEY"
python scripts/verify_public_r2.py
```

Cloudflare R2 is strongly consistent for object reads after a successful PUT,
so a validator-side public fetch should see the new object once upload returns.

## 6. Alpha gate dry-run

Keep alpha disabled first:

```text
MANTIS_USE_ALPHA_MODELS=false
```

When local backtests justify alpha, generate and preview a gate:

```bash
python scripts/write_lane_alpha_gate.py \
  --candidate artifacts/backtests/alpha_candidate.json \
  --baseline artifacts/backtests/data_baseline.json \
  --lanes FUNDINGXSEC,LBFGS \
  --out artifacts/alpha_deployment_gate.json

python scripts/preview_alpha_deployment_plan.py --use-alpha --require-gate
python scripts/rehearse_production_deployment.py --feature-diagnostics
```

Then enable only the approved lanes:

```text
MANTIS_USE_ALPHA_MODELS=true
MANTIS_ALPHA_REQUIRE_GATE=true
MANTIS_ALPHA_ENABLED_LANES=FUNDINGXSEC,LBFGS
```

## 7. Controlled live upload

Only after all previous checks pass:

```bash
python scripts/controlled_live_upload.py --confirm-hotkey "$MANTIS_HOTKEY"
python scripts/check_health.py
python scripts/verify_public_r2.py
```

If anything fails, revert to dry-run or rollback alpha:

```bash
python scripts/rollback_alpha_gate.py --reason "Stage 11 rehearsal rollback"
```

## 8. Enable continuous miner loop

```bash
sudo systemctl enable --now mantis-miner.service
sudo systemctl status mantis-miner.service
journalctl -u mantis-miner.service -f
```

Continue watching:

```bash
python scripts/check_health.py
python scripts/check_data_worker_health.py
python scripts/report_data_coverage.py
python scripts/verify_public_r2.py
```
