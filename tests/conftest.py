import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.data_gen import write_sample_files  # noqa: E402
from app.rbac import load_users  # noqa: E402
from app.service import load_sample_data  # noqa: E402
from app.storage import Database  # noqa: E402


@pytest.fixture(scope="session")
def sample_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("sample")
    write_sample_files(d)
    return d


@pytest.fixture()
def db(sample_dir):
    database = Database(":memory:")
    load_sample_data(database, sample_dir)
    return database


@pytest.fixture(scope="session")
def users():
    return load_users(ROOT / "config" / "users.example.json")
