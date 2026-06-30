from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sn123_mantis_miner.mantis_public import config as mantis_config


def _load_dotenv_if_available() -> None:
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:
        return
    load_dotenv()


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _env_path(name: str, default: str) -> Path:
    raw = os.getenv(name)
    return Path(raw if raw is not None and raw.strip() else default)


@dataclass(frozen=True)
class Settings:
    """Runtime settings for Stage 7 live-data miner operations."""

    hotkey: str
    owner_hpke_public_key_hex: str
    lock_seconds: int
    dry_run: bool

    encrypted_payload_out: Path
    cycle_seconds: float = 60.0
    max_cycles: Optional[int] = None
    upload_attempts: int = 3
    upload_retry_sleep_seconds: float = 1.0
    verify_after_upload: bool = True
    max_payload_bytes: int = 25 * 1024 * 1024

    r2_public_url: Optional[str] = None
    r2_bucket_name: Optional[str] = None
    r2_endpoint_url: Optional[str] = None
    r2_access_key_id: Optional[str] = None
    r2_secret_access_key: Optional[str] = None
    r2_region_name: str = "auto"

    # Stage 4/5 fallback baseline signal configuration.
    baseline_amplitude: float = 0.12

    # Stage 5/6 causal data infrastructure and data-driven baseline controls.
    data_cache_path: Path = Path("artifacts/mantis_data.sqlite3")
    use_data_models: bool = True
    use_alpha_models: bool = False
    alpha_enabled_lanes: str = "auto"
    alpha_gate_path: Path = Path("artifacts/alpha_deployment_gate.json")
    alpha_require_gate: bool = False
    alpha_gate_max_age_seconds: float = 7 * 24 * 3600
    market_candle_interval_ms: int = 60_000
    data_market_lookback: int = 96
    data_funding_lookback: int = 16
    max_candle_age_ms: int = 180_000
    max_funding_age_ms: int = 86_400_000

    # Stage 7 live public-data feed worker controls.
    binance_futures_base_url: str = "https://fapi.binance.com"
    binance_spot_base_url: str = "https://api.binance.com"
    data_feed_interval_seconds: float = 60.0
    data_feed_max_cycles: Optional[int] = None
    data_feed_assets: str = "auto"
    data_feed_funding_assets: str = "auto"
    data_feed_candle_source: str = "futures"
    data_feed_candle_interval: str = "1m"
    data_feed_lookback_minutes: int = 720
    data_feed_funding_lookback_hours: int = 72
    data_feed_max_pages: int = 3
    data_feed_candle_limit: int = 1000
    data_feed_funding_limit: int = 1000
    data_feed_candle_safety_lag_ms: int = 5_000
    data_feed_funding_safety_lag_ms: int = 60_000
    data_feed_timeout_seconds: float = 10.0
    data_feed_http_attempts: int = 3
    data_feed_http_backoff_seconds: float = 1.0
    data_worker_heartbeat_path: Path = Path("artifacts/data_worker_heartbeat.json")
    data_worker_heartbeat_max_age_seconds: float = 180.0

    # Stage 3/4 operational hardening.
    log_dir: Path = Path("logs")
    log_level: str = "INFO"
    json_logs: bool = True
    log_console: bool = True
    log_file_miner: str = "mantis_miner.jsonl"
    log_file_data_worker: str = "mantis_data_worker.jsonl"
    log_max_bytes: int = 10 * 1024 * 1024
    log_backup_count: int = 5
    heartbeat_path: Path = Path("artifacts/heartbeat.json")
    heartbeat_max_age_seconds: float = 180.0
    operational_status_path: Path = Path("artifacts/operational_status.json")

    stale_state_path: Path = Path("artifacts/freshness_state.json")
    stale_max_history: int = 64
    stale_repeated_lookback: int = 3
    stale_min_std: float = 1e-8
    stale_min_points: int = 5
    stale_fail_repeated: bool = False
    stale_fail_low_variance: bool = False

    public_verify_after_upload: bool = True
    public_verify_timeout_seconds: float = 10.0
    public_verify_attempts: int = 3
    public_verify_retry_sleep_seconds: float = 1.0

    cache_freshness_check: bool = True
    cache_freshness_check_in_dry_run: bool = False
    cache_freshness_fail_hard: bool = True
    cache_freshness_require_all_candles: bool = True
    cache_freshness_require_all_funding: bool = False

    alert_enabled: bool = True
    alert_webhook_url: Optional[str] = None
    alert_file_path: Optional[Path] = Path("artifacts/alerts.jsonl")
    alert_on_success: bool = False

    @classmethod
    def from_env(cls, *, load_dotenv_file: bool = True) -> "Settings":
        if load_dotenv_file:
            _load_dotenv_if_available()
        cycle_seconds = _env_float("MANTIS_CYCLE_SECONDS", 60.0)
        return cls(
            hotkey=os.getenv("MANTIS_HOTKEY", ""),
            owner_hpke_public_key_hex=os.getenv(
                "MANTIS_OWNER_HPKE_PUBLIC_KEY_HEX",
                getattr(mantis_config, "OWNER_HPKE_PUBLIC_KEY_HEX", ""),
            ),
            lock_seconds=_env_int(
                "MANTIS_LOCK_SECONDS",
                int(getattr(mantis_config, "TLOCK_DEFAULT_LOCK_SECONDS", 30)),
            ),
            dry_run=_env_bool("MANTIS_DRY_RUN", True),
            encrypted_payload_out=_env_path(
                "MANTIS_ENCRYPTED_PAYLOAD_OUT", "artifacts/encrypted_payload.json"
            ),
            cycle_seconds=cycle_seconds,
            max_cycles=(
                None
                if os.getenv("MANTIS_MAX_CYCLES", "").strip() == ""
                else int(os.getenv("MANTIS_MAX_CYCLES", "0"))
            ),
            upload_attempts=_env_int("MANTIS_UPLOAD_ATTEMPTS", 3),
            upload_retry_sleep_seconds=_env_float("MANTIS_UPLOAD_RETRY_SLEEP_SECONDS", 1.0),
            baseline_amplitude=_env_float("MANTIS_BASELINE_AMPLITUDE", 0.12),
            data_cache_path=_env_path("MANTIS_DATA_CACHE_PATH", "artifacts/mantis_data.sqlite3"),
            use_data_models=_env_bool("MANTIS_USE_DATA_MODELS", True),
            use_alpha_models=_env_bool("MANTIS_USE_ALPHA_MODELS", False),
            alpha_enabled_lanes=os.getenv("MANTIS_ALPHA_ENABLED_LANES", "auto"),
            alpha_gate_path=_env_path("MANTIS_ALPHA_GATE_PATH", "artifacts/alpha_deployment_gate.json"),
            alpha_require_gate=_env_bool("MANTIS_ALPHA_REQUIRE_GATE", False),
            alpha_gate_max_age_seconds=_env_float("MANTIS_ALPHA_GATE_MAX_AGE_SECONDS", 7 * 24 * 3600),
            market_candle_interval_ms=_env_int("MANTIS_MARKET_CANDLE_INTERVAL_MS", 60_000),
            data_market_lookback=_env_int("MANTIS_DATA_MARKET_LOOKBACK", 96),
            data_funding_lookback=_env_int("MANTIS_DATA_FUNDING_LOOKBACK", 16),
            max_candle_age_ms=_env_int("MANTIS_MAX_CANDLE_AGE_MS", 180_000),
            max_funding_age_ms=_env_int("MANTIS_MAX_FUNDING_AGE_MS", 86_400_000),
            binance_futures_base_url=os.getenv("MANTIS_BINANCE_FUTURES_BASE_URL", "https://fapi.binance.com"),
            binance_spot_base_url=os.getenv("MANTIS_BINANCE_SPOT_BASE_URL", "https://api.binance.com"),
            data_feed_interval_seconds=_env_float("MANTIS_DATA_FEED_INTERVAL_SECONDS", 60.0),
            data_feed_max_cycles=(
                None
                if os.getenv("MANTIS_DATA_FEED_MAX_CYCLES", "").strip() == ""
                else int(os.getenv("MANTIS_DATA_FEED_MAX_CYCLES", "0"))
            ),
            data_feed_assets=os.getenv("MANTIS_DATA_FEED_ASSETS", "auto"),
            data_feed_funding_assets=os.getenv("MANTIS_DATA_FEED_FUNDING_ASSETS", "auto"),
            data_feed_candle_source=os.getenv("MANTIS_DATA_FEED_CANDLE_SOURCE", "futures"),
            data_feed_candle_interval=os.getenv("MANTIS_DATA_FEED_CANDLE_INTERVAL", "1m"),
            data_feed_lookback_minutes=_env_int("MANTIS_DATA_FEED_LOOKBACK_MINUTES", 720),
            data_feed_funding_lookback_hours=_env_int("MANTIS_DATA_FEED_FUNDING_LOOKBACK_HOURS", 72),
            data_feed_max_pages=_env_int("MANTIS_DATA_FEED_MAX_PAGES", 3),
            data_feed_candle_limit=_env_int("MANTIS_DATA_FEED_CANDLE_LIMIT", 1000),
            data_feed_funding_limit=_env_int("MANTIS_DATA_FEED_FUNDING_LIMIT", 1000),
            data_feed_candle_safety_lag_ms=_env_int("MANTIS_DATA_FEED_CANDLE_SAFETY_LAG_MS", 5_000),
            data_feed_funding_safety_lag_ms=_env_int("MANTIS_DATA_FEED_FUNDING_SAFETY_LAG_MS", 60_000),
            data_feed_timeout_seconds=_env_float("MANTIS_DATA_FEED_TIMEOUT_SECONDS", 10.0),
            data_feed_http_attempts=_env_int("MANTIS_DATA_FEED_HTTP_ATTEMPTS", 3),
            data_feed_http_backoff_seconds=_env_float("MANTIS_DATA_FEED_HTTP_BACKOFF_SECONDS", 1.0),
            data_worker_heartbeat_path=_env_path("MANTIS_DATA_WORKER_HEARTBEAT_PATH", "artifacts/data_worker_heartbeat.json"),
            data_worker_heartbeat_max_age_seconds=_env_float("MANTIS_DATA_WORKER_HEARTBEAT_MAX_AGE_SECONDS", 180.0),
            verify_after_upload=_env_bool("MANTIS_VERIFY_AFTER_UPLOAD", True),
            max_payload_bytes=_env_int("MANTIS_MAX_PAYLOAD_BYTES", 25 * 1024 * 1024),
            r2_public_url=os.getenv("MANTIS_R2_PUBLIC_URL"),
            r2_bucket_name=os.getenv("MANTIS_R2_BUCKET_NAME"),
            r2_endpoint_url=os.getenv("MANTIS_R2_ENDPOINT_URL"),
            r2_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            r2_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            r2_region_name=os.getenv("AWS_DEFAULT_REGION", "auto"),
            log_dir=_env_path("MANTIS_LOG_DIR", "logs"),
            log_level=os.getenv("MANTIS_LOG_LEVEL", "INFO"),
            json_logs=_env_bool("MANTIS_JSON_LOGS", True),
            log_console=_env_bool("MANTIS_LOG_CONSOLE", True),
            log_file_miner=os.getenv("MANTIS_LOG_FILE_MINER", "mantis_miner.jsonl"),
            log_file_data_worker=os.getenv("MANTIS_LOG_FILE_DATA_WORKER", "mantis_data_worker.jsonl"),
            log_max_bytes=_env_int("MANTIS_LOG_MAX_BYTES", 10 * 1024 * 1024),
            log_backup_count=_env_int("MANTIS_LOG_BACKUP_COUNT", 5),
            heartbeat_path=_env_path("MANTIS_HEARTBEAT_PATH", "artifacts/heartbeat.json"),
            operational_status_path=_env_path(
                "MANTIS_OPERATIONAL_STATUS_PATH", "artifacts/operational_status.json"
            ),
            heartbeat_max_age_seconds=_env_float(
                "MANTIS_HEARTBEAT_MAX_AGE_SECONDS", max(180.0, cycle_seconds * 3)
            ),
            stale_state_path=_env_path("MANTIS_STALE_STATE_PATH", "artifacts/freshness_state.json"),
            stale_max_history=_env_int("MANTIS_STALE_MAX_HISTORY", 64),
            stale_repeated_lookback=_env_int("MANTIS_STALE_REPEATED_LOOKBACK", 3),
            stale_min_std=_env_float("MANTIS_STALE_MIN_STD", 1e-8),
            stale_min_points=_env_int("MANTIS_STALE_MIN_POINTS", 5),
            stale_fail_repeated=_env_bool("MANTIS_STALE_FAIL_REPEATED", False),
            stale_fail_low_variance=_env_bool("MANTIS_STALE_FAIL_LOW_VARIANCE", False),
            public_verify_after_upload=_env_bool("MANTIS_PUBLIC_VERIFY_AFTER_UPLOAD", True),
            public_verify_timeout_seconds=_env_float("MANTIS_PUBLIC_VERIFY_TIMEOUT_SECONDS", 10.0),
            public_verify_attempts=_env_int("MANTIS_PUBLIC_VERIFY_ATTEMPTS", 3),
            public_verify_retry_sleep_seconds=_env_float("MANTIS_PUBLIC_VERIFY_RETRY_SLEEP_SECONDS", 1.0),
            cache_freshness_check=_env_bool("MANTIS_CACHE_FRESHNESS_CHECK", True),
            cache_freshness_check_in_dry_run=_env_bool("MANTIS_CACHE_FRESHNESS_CHECK_IN_DRY_RUN", False),
            cache_freshness_fail_hard=_env_bool("MANTIS_CACHE_FRESHNESS_FAIL_HARD", True),
            cache_freshness_require_all_candles=_env_bool("MANTIS_CACHE_FRESHNESS_REQUIRE_ALL_CANDLES", True),
            cache_freshness_require_all_funding=_env_bool("MANTIS_CACHE_FRESHNESS_REQUIRE_ALL_FUNDING", False),
            alert_enabled=_env_bool("MANTIS_ALERT_ENABLED", True),
            alert_webhook_url=os.getenv("MANTIS_ALERT_WEBHOOK_URL") or None,
            alert_file_path=(
                None
                if os.getenv("MANTIS_ALERT_FILE_PATH", "artifacts/alerts.jsonl").strip().lower()
                in {"", "none", "off", "false"}
                else Path(os.getenv("MANTIS_ALERT_FILE_PATH", "artifacts/alerts.jsonl"))
            ),
            alert_on_success=_env_bool("MANTIS_ALERT_ON_SUCCESS", False),
        )

    def require_hotkey(self) -> str:
        if not self.hotkey:
            raise ValueError("MANTIS_HOTKEY is required for encryption/upload.")
        return self.hotkey

    def require_owner_public_key(self) -> str:
        if not self.owner_hpke_public_key_hex:
            raise ValueError("MANTIS_OWNER_HPKE_PUBLIC_KEY_HEX is required.")
        return self.owner_hpke_public_key_hex

    def r2_config(self):
        from sn123_mantis_miner.payload.upload_r2 import R2UploadConfig

        return R2UploadConfig(
            bucket_name=self.r2_bucket_name or "",
            endpoint_url=self.r2_endpoint_url or "",
            access_key_id=self.r2_access_key_id or "",
            secret_access_key=self.r2_secret_access_key or "",
            public_url=self.r2_public_url or "",
            region_name=self.r2_region_name,
            verify_after_upload=self.verify_after_upload,
            max_payload_bytes=self.max_payload_bytes,
        )
