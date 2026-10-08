import os

import pytest

# Run Qt tests headless (no window pops up, works on CI and on any dev machine).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's OBS_* environment variables out of the tests."""
    for name in list(os.environ):
        if name.startswith("OBS_"):
            monkeypatch.delenv(name)
