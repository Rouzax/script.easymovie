"""Shared pytest configuration for EasyMovie tests."""
import os
import sys

import pytest

# Add project root to sys.path so 'from resources.lib...' imports work
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)


@pytest.fixture(autouse=True, scope="session")
def reset_logger():
    """Reset StructuredLogger between test sessions to prevent cross-test pollution."""
    from resources.lib.utils import StructuredLogger
    StructuredLogger._initialized = False
    yield
    StructuredLogger._initialized = False


@pytest.fixture
def kodi(tmp_path, monkeypatch):
    """A fake Kodi with a copy of the add-on installed under tmp_path."""
    from clone_kodi import FakeKodi

    from resources.lib import utils
    # Cached by an earlier test, or left for a later one.
    monkeypatch.setattr(utils, '_addon', None)
    return FakeKodi(tmp_path, monkeypatch)
