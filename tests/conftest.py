"""Purpose: Isolate command tests within the engine and replace credentials.
Inputs: Pytest monkeypatch and a private working directory.
Outputs: Synthetic input and output paths.
Depends: pytest, jev_client and Python standard library.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from rct_filter import jev_client


@pytest.fixture
def workspace(monkeypatch):
    monkeypatch.setattr(
        jev_client, "os", SimpleNamespace(getenv=lambda name: "synthetic-key")
    )
    with TemporaryDirectory(dir=".") as directory:
        monkeypatch.chdir(directory)
        yield Path("references.csv"), Path("references-rct")
        monkeypatch.chdir("..")
