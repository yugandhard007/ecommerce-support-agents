import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("AWS_REGION", "us-west-2")


@pytest.fixture(scope="session")
def db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("store") / "store.db"
    subprocess.run([sys.executable, str(ROOT / "data" / "generate_store.py"), "--out", str(path)], check=True)
    return path


@pytest.fixture(scope="session")
def db(db_path):
    from app.store import StoreDB
    return StoreDB(db_path)


@pytest.fixture
def settings(db_path, monkeypatch):
    monkeypatch.setenv("STORE_DB", str(db_path))
    monkeypatch.delenv("ACTIONS_TABLE", raising=False)
    monkeypatch.delenv("MEMORY_ID", raising=False)
    from app.config import get_settings
    return get_settings()
