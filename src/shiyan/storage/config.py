"""Configuration model, validation, and atomic persistence."""

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

_logger = logging.getLogger(__name__)


@dataclass(slots=True)
class Config:
    """User-facing configuration.  All fields have safe defaults."""

    # Hotkey
    hotkey: str = "right_ctrl"

    # Audio
    audio_max_duration_seconds: float = 300.0
    audio_sample_rate: int = 16_000

    # STT
    stt_engine: str = "sensevoice"
    stt_num_threads: int | None = None  # None = auto

    # Queue
    queue_max_unfinished: int = 3

    # History
    history_enabled: bool = True
    history_retention_days: int = 0  # 0 = permanent

    # Audio retention
    audio_retention_days: int = 7
    audio_capacity_mb: int = 500

    # Logging
    log_level: str = "INFO"
    log_retention_days: int = 7

    # Injection
    paste_delay_ms: int = 180

    # Enhancement (M1 optional, default off)
    enhancement_enabled: bool = False
    llm_model: str | None = None
    llm_api_key_ref: str | None = None  # Credential manager reference, NOT the key itself
    llm_timeout_seconds: float = 2.0

    # Privacy
    strict_offline: bool = False
    sensitive_processes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Config":
        """Create Config from dict, ignoring unknown keys for forward compatibility."""
        known = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in known}
        return cls(**filtered)

    def validate(self) -> list[str]:
        """Return a list of human-readable validation errors; empty list means valid."""
        errors: list[str] = []
        if not 10 <= self.audio_max_duration_seconds <= 3600:
            errors.append("audio_max_duration_seconds must be between 10 and 3600")
        if not 1 <= self.queue_max_unfinished <= 20:
            errors.append("queue_max_unfinished must be between 1 and 20")
        if self.audio_sample_rate <= 0:
            errors.append("audio_sample_rate must be positive")
        if self.history_retention_days < 0:
            errors.append("history_retention_days must not be negative")
        if self.audio_retention_days < 0:
            errors.append("audio_retention_days must not be negative")
        if self.audio_capacity_mb < 0:
            errors.append("audio_capacity_mb must not be negative")
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            errors.append("log_level must be one of DEBUG/INFO/WARNING/ERROR/CRITICAL")
        if self.paste_delay_ms < 0:
            errors.append("paste_delay_ms must not be negative")
        if self.llm_timeout_seconds <= 0:
            errors.append("llm_timeout_seconds must be positive")
        return errors


class ConfigStoreError(RuntimeError):
    pass


class ConfigStore:
    """Atomic read/write of JSON configuration with corruption fallback."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> Config:
        """Load config from disk; fall back to defaults if missing or corrupt."""
        if not self._path.exists():
            _logger.info("Config not found at %s, using defaults", self._path)
            return Config()

        try:
            text = self._path.read_text(encoding="utf-8")
            data = json.loads(text)
            if not isinstance(data, dict):
                raise ConfigStoreError("config file is not a JSON object")
            config = Config.from_dict(data)
            errors = config.validate()
            if errors:
                _logger.warning("Config validation errors at %s: %s", self._path, errors)
                # Keep the config but warn; don't block startup for validation issues
            return config
        except json.JSONDecodeError as exc:
            _logger.error("Config is corrupt at %s: %s", self._path, exc)
            return self._handle_corrupt()
        except Exception as exc:
            _logger.error("Config load failed at %s: %s", self._path, exc)
            return self._handle_corrupt()

    def save(self, config: Config) -> None:
        """Atomically write config to disk using temp + rename."""
        errors = config.validate()
        if errors:
            raise ConfigStoreError(f"cannot save invalid config: {errors}")

        self._path.parent.mkdir(parents=True, exist_ok=True)
        data = config.to_dict()
        text = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"

        # Write to temp file in same directory, then rename
        temp = self._path.with_suffix(f".tmp.{id(text)}")
        try:
            temp.write_text(text, encoding="utf-8")
            temp.replace(self._path)
            _logger.info("Config saved to %s", self._path)
        except Exception:
            if temp.exists():
                temp.unlink(missing_ok=True)
            raise

    def reset_to_defaults(self) -> Config:
        """Remove existing config and return fresh defaults."""
        if self._path.exists():
            backup = self._path.with_suffix(".json.bak")
            self._path.replace(backup)
            _logger.info("Config reset; old file backed up to %s", backup)
        return Config()

    def _handle_corrupt(self) -> Config:
        """Preserve corrupt file and return defaults."""
        if self._path.exists():
            backup = self._path.with_suffix(f".json.bak.{self._path.stat().st_mtime}")
            try:
                self._path.replace(backup)
                _logger.error("Corrupt config moved to %s; using defaults", backup)
            except Exception as exc:
                _logger.error("Could not backup corrupt config: %s", exc)
        return Config()
