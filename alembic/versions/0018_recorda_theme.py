"""daily recorda themes

Revision ID: 0018_recorda_theme
Revises: 0017_trend_week
Create Date: 2026-12-02

Tabelas novas `recorda_theme` e `recorda_theme_day`, temas iniciais e a coluna
nula `recorda.theme_id` (não reescreve a tabela; recordas existentes ficam sem
tema).
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0018_recorda_theme"
down_revision: str | None = "0017_trend_week"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK_NAME = "fk_recorda_theme_id"

# A posição na lista define o ID e a ordem em que os temas entram pela primeira vez.
LAUNCH_THEMES: tuple[str, ...] = (
    "Saudade",
    "Amor",
    "Risada",
    "Diversão",
    "Felicidade",
    "Algo que te faz rir",
    "Alguém que te irrita",
    "Amizade",
    "Família",
    "Liberdade",
    "Nostalgia",
    "Calma",
    "Coragem",
    "Gratidão",
    "Um lugar que você ama",
    "Seu lugar favorito da casa",
    "O que te acalma",
    "Algo que você aprendeu",
    "Uma conquista",
    "Um recomeço",
    "Domingo",
    "Fim de tarde",
    "Madrugada",
    "Chuva",
    "Sol",
    "Comida boa",
    "Seu bicho de estimação",
    "Alguém que você admira",
    "Um dia comum",
    "Algo que te dá energia",
    "Uma mania sua",
    "O que tem na sua mesa agora",
    "Um caminho de todo dia",
    "Algo que te surpreendeu",
    "Primeira vez",
    "Uma vista bonita",
    "Bagunça",
    "Preguiça",
    "Orgulho",
    "Um abraço",
)


def theme_id(position: int) -> str:
    return f"7e4e0000-0000-4000-8000-{position:012d}"


def upgrade() -> None:
    op.create_table(
        "recorda_theme",
        sa.Column(
            "theme_id",
            sa.Uuid(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("title", sa.String(length=60), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("theme_id"),
    )
    op.create_table(
        "recorda_theme_day",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("theme_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["theme_id"], ["recorda_theme.theme_id"]),
        sa.PrimaryKeyConstraint("day"),
    )
    op.create_index("ix_recorda_theme_day_theme_id", "recorda_theme_day", ["theme_id"])

    insert = sa.text(
        "INSERT INTO recorda_theme (theme_id, title) "
        "VALUES (CAST(:theme_id AS uuid), :title) "
        "ON CONFLICT (theme_id) DO NOTHING"
    )
    connection = op.get_bind()
    for position, title in enumerate(LAUNCH_THEMES, start=1):
        connection.execute(insert, {"theme_id": theme_id(position), "title": title})

    op.add_column("recorda", sa.Column("theme_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        FK_NAME, "recorda", "recorda_theme", ["theme_id"], ["theme_id"]
    )
    op.create_index("ix_recorda_theme_id", "recorda", ["theme_id"])


def downgrade() -> None:
    # Os recordas continuam; só perdem a referência ao tema.
    op.drop_index("ix_recorda_theme_id", table_name="recorda")
    op.drop_constraint(FK_NAME, "recorda", type_="foreignkey")
    op.drop_column("recorda", "theme_id")
    op.drop_table("recorda_theme_day")
    op.drop_table("recorda_theme")
