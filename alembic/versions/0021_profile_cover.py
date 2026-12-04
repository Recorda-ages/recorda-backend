"""profile cover: mode, chosen music images and own photo

Revision ID: 0021_profile_cover
Revises: 0020_trends_2026
Create Date: 2026-12-04

Só colunas novas em app_user, com padrão AUTO: as contas existentes continuam com a
capa montada pelo app.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0021_profile_cover"
down_revision: str | None = "0020_trends_2026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("app_user") as batch:
        batch.add_column(
            sa.Column("cover_mode", sa.String(), nullable=False, server_default="AUTO")
        )
        batch.add_column(sa.Column("cover_image_urls", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("cover_photo_url", sa.String(), nullable=True))
        batch.create_check_constraint(
            "ck_app_user_cover_mode", "cover_mode IN ('AUTO', 'MUSIC', 'PHOTO')"
        )


def downgrade() -> None:
    with op.batch_alter_table("app_user") as batch:
        batch.drop_constraint("ck_app_user_cover_mode", type_="check")
        batch.drop_column("cover_photo_url")
        batch.drop_column("cover_image_urls")
        batch.drop_column("cover_mode")
