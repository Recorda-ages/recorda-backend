"""seasonal trends: favorites of 2026

Revision ID: 0020_trends_2026
Revises: 0019_push
Create Date: 2026-12-04

Coluna nova `trend.queue_until` (nula em todas as Trends existentes, que seguem
na fila como antes) e as Trends de fim de ano de 2026. Elas passam na frente
da fila até a semana de 11/01/2027 e depois saem do sorteio, sem voltar quando
a fila recicla.

Os IDs são fixos para que o upgrade seja idempotente e o downgrade apague
apenas estas linhas, e só as que ainda não foram publicadas nem respondidas.
"""

from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa

from alembic import op

revision: str = "0020_trends_2026"
down_revision: str | None = "0019_push"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Segunda-feira da última semana em que elas podem ser sorteadas.
QUEUE_UNTIL = date(2027, 1, 11)

# (título, pergunta, tipo, quantidade). A posição define o ID e a ordem na fila.
TRENDS_2026: tuple[tuple[str, str, str, int], ...] = (
    (
        "Álbuns favoritos de 2026",
        "Os seis álbuns que mais marcaram o seu 2026.",
        "ALBUM",
        6,
    ),
    (
        "Artistas favoritos de 2026",
        "Os seis artistas que mais fizeram parte do seu 2026.",
        "ARTIST",
        6,
    ),
    (
        "Músicas favoritas de 2026",
        "As seis músicas que mais tocaram no seu 2026.",
        "TRACK",
        6,
    ),
    (
        "Descobertas de 2026",
        "Os artistas que você conheceu em 2026 e não parou mais de ouvir.",
        "ARTIST",
        5,
    ),
    (
        "A música de 2026",
        "Se o seu 2026 tivesse uma música só, seria esta.",
        "TRACK",
        1,
    ),
    (
        "O álbum de 2026",
        "O disco que define o seu 2026.",
        "ALBUM",
        1,
    ),
)


def trend_id(position: int) -> str:
    return f"7e4d2026-0000-4000-8000-{position:012d}"


SEED_IDS = tuple(trend_id(i) for i in range(1, len(TRENDS_2026) + 1))


def upgrade() -> None:
    op.add_column("trend", sa.Column("queue_until", sa.Date(), nullable=True))

    insert = sa.text(
        "INSERT INTO trend "
        "(trend_id, title, prompt, item_type, item_count, queue_until) "
        "VALUES (CAST(:trend_id AS uuid), :title, :prompt, :item_type, "
        ":item_count, :queue_until) "
        "ON CONFLICT (trend_id) DO NOTHING"
    )
    connection = op.get_bind()
    for position, (title, prompt, item_type, item_count) in enumerate(
        TRENDS_2026, start=1
    ):
        connection.execute(
            insert,
            {
                "trend_id": trend_id(position),
                "title": title,
                "prompt": prompt,
                "item_type": item_type,
                "item_count": item_count,
                "queue_until": QUEUE_UNTIL,
            },
        )


def downgrade() -> None:
    # Publicadas ou respondidas ficam: apagar levaria junto a semana e o
    # conteúdo dos usuários. Sem a coluna, elas viram Trends comuns da fila.
    op.get_bind().execute(
        sa.text(
            "DELETE FROM trend WHERE trend_id = ANY(CAST(:ids AS uuid[])) "
            "AND NOT EXISTS ("
            "SELECT 1 FROM trend_response r WHERE r.trend_id = trend.trend_id) "
            "AND NOT EXISTS ("
            "SELECT 1 FROM trend_week w WHERE w.trend_id = trend.trend_id)"
        ),
        {"ids": list(SEED_IDS)},
    )
    op.drop_column("trend", "queue_until")
