"""Tests for the Windows single-instance mutex."""

from uuid import uuid4

import pytest

from shiyan.platform_win.single_instance import SingleInstanceLock

pytestmark = pytest.mark.skipif(
    __import__("sys").platform != "win32", reason="Windows Named Mutex only"
)


def test_second_acquisition_is_rejected() -> None:
    name = rf"Local\Shiyan.Test.{uuid4()}"
    first = SingleInstanceLock.acquire(name)
    assert first is not None
    try:
        assert SingleInstanceLock.acquire(name) is None
    finally:
        first.close()


def test_close_allows_reacquisition() -> None:
    name = rf"Local\Shiyan.Test.{uuid4()}"
    first = SingleInstanceLock.acquire(name)
    assert first is not None
    first.close()
    first.close()  # idempotent

    second = SingleInstanceLock.acquire(name)
    assert second is not None
    second.close()


def test_distinct_names_do_not_conflict() -> None:
    first = SingleInstanceLock.acquire(rf"Local\Shiyan.Test.{uuid4()}")
    second = SingleInstanceLock.acquire(rf"Local\Shiyan.Test.{uuid4()}")
    assert first is not None
    assert second is not None
    first.close()
    second.close()
