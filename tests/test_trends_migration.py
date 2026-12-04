"""Migrations das Trends em PostgreSQL descartável: dados existentes intactos."""

from datetime import date

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import func, inspect, select, text

from alembic import command
from app.core.config import settings
from app.db.session import Base
from app.models import Notification, Recorda, RecordaTheme, Trend, TrendResponse
from app.models.notification import TYPE_LIKE, TYPE_TREND_LIKE
from app.repositories import trend_repository
from app.services import notification_service
from tests.factories import (
    add_notification,
    add_recorda,
    add_trend_response,
    add_user,
)

pytestmark = pytest.mark.postgres

TREND_TABLES = {
    "trend",
    "trend_response",
    "trend_response_item",
    "trend_response_like",
    "trend_response_comment",
    "trend_week",
    "recorda_theme",
    "recorda_theme_day",
    "push_device",
    "push_campaign",
}


@pytest.fixture
def alembic_at(pg_db, pg_database_url):
    """Roda upgrade/downgrade na mesma base usada pela sessão do teste."""
    config = Config("alembic.ini")
    previous_url = settings.database_url

    def _run(action: str, revision: str) -> None:
        pg_db.close()
        settings.database_url = pg_database_url
        try:
            getattr(command, action)(config, revision)
        finally:
            settings.database_url = previous_url

    return _run


def test_seed_has_fifty_drawable_trends_without_creator(pg_db):
    trends = pg_db.scalars(select(Trend)).all()

    assert len(trends) == 58
    assert all(t.creator_id is None and t.deleted_at is None for t in trends)
    assert all(len(t.prompt) <= 160 and len(t.title) <= 80 for t in trends)
    assert {t.item_count for t in trends} <= {1, 3, 4, 5, 6}
    assert {t.item_type for t in trends} == {"ALBUM", "ARTIST", "TRACK", "MIXED"}


def test_trends_of_2026_lead_the_queue_until_january(pg_db):
    seasonal = pg_db.scalars(
        select(Trend).where(Trend.queue_until.is_not(None)).order_by(Trend.trend_id)
    ).all()

    assert [t.title for t in seasonal] == [
        "Álbuns favoritos de 2026",
        "Artistas favoritos de 2026",
        "Músicas favoritas de 2026",
        "Descobertas de 2026",
        "A música de 2026",
        "O álbum de 2026",
    ]
    assert {t.queue_until for t in seasonal} == {date(2027, 1, 11)}
    # Sem semanas publicadas, a primeira da fila é a de álbuns; depois de 11/01/2027,
    # nenhuma delas é sorteada.
    first = trend_repository.next_queued_trend(pg_db, date(2026, 12, 7))
    assert first.title == "Álbuns favoritos de 2026"
    assert (
        trend_repository.next_queued_trend(pg_db, date(2027, 1, 18)).queue_until is None
    )


def test_seed_has_forty_daily_themes(pg_db):
    themes = pg_db.scalars(select(RecordaTheme)).all()

    assert len(themes) == 40
    assert {"Saudade", "Amor", "Alguém que te irrita"} <= {t.title for t in themes}


def test_models_match_migrations(pg_db):
    context = MigrationContext.configure(pg_db.connection())

    # Os índices trigram de busca existem só nas migrations, desde antes das Trends.
    diff = compare_metadata(context, Base.metadata)
    assert [d for d in diff if "_trgm" not in str(d)] == []


def test_round_trip_keeps_existing_data(pg_db, alembic_at):
    author = add_user(pg_db, "author")
    fan = add_user(pg_db, "fan")
    recorda = add_recorda(pg_db, author)
    social = add_notification(
        pg_db, author, TYPE_LIKE, sender=fan, recorda_id=recorda.recorda_id
    )
    social_id, recorda_id = social.notification_id, recorda.recorda_id
    trend = pg_db.scalars(select(Trend).order_by(Trend.trend_id)).first()
    answer = add_trend_response(pg_db, author, trend)
    add_notification(
        pg_db,
        author,
        TYPE_TREND_LIKE,
        sender=fan,
        trend_response_id=answer.response_id,
    )
    page = notification_service.list_notifications(
        pg_db, author.user_id, limit=20, offset=0, include_trends=True
    )
    assert page.unread_count == 2

    alembic_at("downgrade", "0015_trend_seed")
    assert pg_db.scalars(select(Notification.notification_id)).all() == [social_id]
    columns = {c["name"] for c in inspect(pg_db.bind).get_columns("notification")}
    assert "trend_response_id" not in columns
    pg_db.rollback()

    # A Trend com resposta fica; as outras 51 do lançamento saem.
    alembic_at("downgrade", "0014_trends")
    assert pg_db.scalar(select(func.count()).select_from(Trend)) == 1
    pg_db.rollback()

    alembic_at("upgrade", "0015_trend_seed")
    assert pg_db.scalar(select(func.count()).select_from(Trend)) == 52
    pg_db.rollback()

    pg_db.execute(text("DELETE FROM trend_response_item"))
    pg_db.execute(text("DELETE FROM trend_response"))
    pg_db.commit()
    alembic_at("downgrade", "0013_notification_moderation")
    tables = set(inspect(pg_db.bind).get_table_names())
    assert tables.isdisjoint(TREND_TABLES)
    assert pg_db.scalar(select(Recorda.recorda_id)) == recorda_id
    recorda_columns = {c["name"] for c in inspect(pg_db.bind).get_columns("recorda")}
    assert "theme_id" not in recorda_columns
    assert pg_db.scalars(select(Notification.notification_id)).all() == [social_id]
    pg_db.rollback()

    alembic_at("upgrade", "head")
    assert TREND_TABLES <= set(inspect(pg_db.bind).get_table_names())
    # As 52 do lançamento e as 6 de 2026.
    assert pg_db.scalar(select(func.count()).select_from(Trend)) == 58
    assert pg_db.scalar(select(func.count()).select_from(TrendResponse)) == 0
