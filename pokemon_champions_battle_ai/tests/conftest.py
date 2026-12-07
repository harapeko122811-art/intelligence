import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcbi import config, gamedata  # noqa: E402


@pytest.fixture(scope="session")
def gd():
    if not config.DB_PATH.exists():
        from scripts.build_database import build
        build(verbose=False)
    return gamedata.load()


@pytest.fixture(scope="session")
def conn():
    from pcbi.data_manager import connect
    c = connect()
    yield c
    c.close()
