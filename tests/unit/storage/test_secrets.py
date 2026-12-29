"""Tests for SecretsStore."""

from unittest.mock import MagicMock

import pytest

from shiyan.storage.secrets import SecretsStore


class TestSecretsStore:
    def test_set_and_get_with_mock_keyring(self) -> None:
        store = SecretsStore()
        # Mock keyring backend
        mock_keyring = MagicMock()
        mock_keyring.get_password.return_value = "secret123"
        store._keyring = mock_keyring
        store._memory.clear()

        store.set("test_user", "secret123")
        mock_keyring.set_password.assert_called_once_with("Shiyan", "test_user", "secret123")

        value = store.get("test_user")
        assert value == "secret123"

    def test_get_falls_back_to_memory(self) -> None:
        store = SecretsStore()
        store._keyring = None  # Simulate unavailable keyring
        store.set("test_user", "fallback_secret")
        assert store.get("test_user") == "fallback_secret"

    def test_delete_removes_from_both(self) -> None:
        store = SecretsStore()
        store._keyring = None
        store.set("user", "pass")
        assert store.delete("user") is True
        assert store.get("user") is None
        assert store.delete("user") is False

    def test_has_backend_false_when_keyring_none(self) -> None:
        store = SecretsStore()
        store._keyring = None
        assert not store.has_backend()

    def test_has_backend_true_when_keyring_present(self) -> None:
        store = SecretsStore()
        store._keyring = MagicMock()
        assert store.has_backend()

    def test_real_keyring_roundtrip(self) -> None:
        """If keyring is available on this machine, verify real roundtrip."""
        store = SecretsStore()
        if store._keyring is None:
            pytest.skip("keyring not available in this environment")

        store.set("shiyan_test_user", "test_password_12345")
        try:
            value = store.get("shiyan_test_user")
            assert value == "test_password_12345"
        finally:
            store.delete("shiyan_test_user")
