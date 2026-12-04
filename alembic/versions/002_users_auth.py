"""Add users and link ownership foreign key.

Revision ID: 002_users_auth
Revises: 001_create_links
Create Date: 2026-12-04
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "002_users_auth"
down_revision: Union[str, None] = "001_create_links"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    with op.batch_alter_table("links") as batch_op:
        batch_op.create_foreign_key(
            "fk_links_user_id_users", "users", ["user_id"], ["id"]
        )


def downgrade() -> None:
    op.execute(sa.text("UPDATE links SET user_id = NULL"))
    with op.batch_alter_table("links") as batch_op:
        batch_op.drop_constraint("fk_links_user_id_users", type_="foreignkey")
    op.drop_table("users")
