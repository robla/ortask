"""Shared fixtures."""

import time

import pytest


@pytest.fixture
def pacific(monkeypatch):
    """Run in America/Los_Angeles, restoring the process zone afterwards."""
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()
