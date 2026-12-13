"""Routine tests call no paid model and need neither the private scores nor an installed homr.

- Model calls are replaced inside the tests (fake responses at the scaneval.llm boundary).
- Tests that read ground truth skip when it is not there (set SCANEVAL_DATA, see README.md).
- Where homr is not installed, its presence check is answered with a placeholder path, so the
  option handling can be tested. No test in this suite starts the program.
"""

import pytest

from scaneval import homr


@pytest.fixture(autouse=True)
def _homr_presence(monkeypatch):
    if homr.binary() is None:
        monkeypatch.setattr(homr, "binary", lambda: "homr-not-installed")
