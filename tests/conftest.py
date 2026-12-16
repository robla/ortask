"""Shared fixtures."""

import os
import time

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_cmdline_main(config):
    """Run in parallel, as if given ``-n auto``, when pytest-xdist is installed.

    The option is None only when xdist is loaded and no ``-n`` was given.
    """
    if (
        getattr(config.option, "numprocesses", 0) is None
        and "PYTEST_XDIST_WORKER" not in os.environ
        and not config.option.collectonly
    ):
        config.option.numprocesses = "auto"


@pytest.fixture
def pacific(monkeypatch):
    """Run in America/Los_Angeles, restoring the process zone afterwards."""
    monkeypatch.setenv("TZ", "America/Los_Angeles")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()
