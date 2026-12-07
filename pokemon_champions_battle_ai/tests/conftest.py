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


@pytest.fixture(scope="session")
def snap(conn):
    from pcbi import meta_analyzer as ma
    return ma.latest_snapshot(conn)


@pytest.fixture(scope="session")
def mkset(gd, conn, snap):
    """Most likely usage-based set of a species (deterministic for a given DB)."""
    from pcbi import meta_analyzer as ma
    from pcbi.models import PokemonSet

    def mk(sid):
        x = ma.likely_sets(conn, gd, snap.id, sid, 1)[0]
        return PokemonSet(sid, x.ability, x.item, x.nature, dict(x.sp), list(x.moves))
    return mk


@pytest.fixture(scope="session")
def pred(gd):
    from pcbi.battle_predictor import Predictor
    return Predictor(gd)
