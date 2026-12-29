"""Credential storage using Windows Credential Manager via keyring."""

import logging
from dataclasses import dataclass
from typing import Any

_logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CredentialRef:
    """A reference to a stored credential, NOT the secret itself."""

    service: str
    username: str


class SecretsStore:
    """Best-effort secret storage using Windows Credential Manager.

    Falls back to an in-memory placeholder if keyring is unavailable.
    """

    _APP_NAME = "Shiyan"

    def __init__(self) -> None:
        self._keyring = self._try_import_keyring()
        self._memory: dict[str, str] = {}

    @staticmethod
    def _try_import_keyring() -> Any | None:
        try:
            import keyring

            return keyring
        except Exception as exc:
            _logger.warning("keyring unavailable (%s); credentials will not persist", exc)
            return None

    def set(self, username: str, password: str) -> None:
        """Store a credential.  `password` is never logged."""
        if self._keyring is not None:
            try:
                self._keyring.set_password(self._APP_NAME, username, password)
                _logger.info("Credential stored for %s", username)
                return
            except Exception as exc:
                _logger.warning("keyring store failed (%s); falling back to memory", exc)
        self._memory[username] = password
        _logger.warning(
            "Credential for %s stored in memory only (will be lost on restart)", username
        )

    def get(self, username: str) -> str | None:
        """Retrieve a credential."""
        if self._keyring is not None:
            try:
                return self._keyring.get_password(self._APP_NAME, username)
            except Exception as exc:
                _logger.warning("keyring retrieve failed (%s); trying memory", exc)
        return self._memory.get(username)

    def delete(self, username: str) -> bool:
        """Delete a credential."""
        found = False
        if self._keyring is not None:
            try:
                self._keyring.delete_password(self._APP_NAME, username)
                found = True
            except Exception:
                pass
        if username in self._memory:
            del self._memory[username]
            found = True
        if found:
            _logger.info("Credential deleted for %s", username)
        return found

    def has_backend(self) -> bool:
        return self._keyring is not None
