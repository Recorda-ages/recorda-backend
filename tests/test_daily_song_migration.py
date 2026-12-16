"""Migration do Adivinha o som em PostgreSQL descartável: só aditiva."""

import pytest
from alembic.config import Config
from sqlalchemy import inspect, select

from alembic import command
from app.core.config import settings
from app.models import DailySongGame, Recorda
from tests.factories import add_recorda, add_user

pytestmark = pytest.mark.postgres

GAME_TABLES = {"daily_song_games", "daily_song_plays"}


def _alembic(pg_db, pg_database_url, action: str, revision: str) -> None:
    pg_db.close()
    previous_url = settings.database_url
    settings.database_url = pg_database_url
    try:
        getattr(command, action)(Config("alembic.ini"), revision)
    finally:
        settings.database_url = previous_url


def test_round_trip_only_touches_the_game_tables(pg_db, pg_database_url):
    author = add_user(pg_db, "author")
    recorda_id = add_recorda(pg_db, author).recorda_id
    before = {
        name: inspect(pg_db.bind).get_columns(name)
        for name in inspect(pg_db.bind).get_table_names()
        if name not in GAME_TABLES
    }
    assert GAME_TABLES <= set(inspect(pg_db.bind).get_table_names())

    _alembic(pg_db, pg_database_url, "downgrade", "0023_trend_show_names")
    tables = set(inspect(pg_db.bind).get_table_names())
    assert tables.isdisjoint(GAME_TABLES)
    assert set(before) == tables
    assert pg_db.scalar(select(Recorda.recorda_id)) == recorda_id
    pg_db.rollback()

    _alembic(pg_db, pg_database_url, "upgrade", "head")
    after = {
        name: inspect(pg_db.bind).get_columns(name)
        for name in inspect(pg_db.bind).get_table_names()
        if name not in GAME_TABLES
    }
    assert {k: [c["name"] for c in v] for k, v in after.items()} == {
        k: [c["name"] for c in v] for k, v in before.items()
    }
    assert pg_db.scalars(select(DailySongGame)).all() == []
