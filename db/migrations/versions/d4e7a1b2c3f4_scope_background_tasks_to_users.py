"""scope_background_tasks_to_users

Revision ID: d4e7a1b2c3f4
Revises: c2a1f4d8e9b0
Create Date: 2026-07-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = "d4e7a1b2c3f4"
down_revision: Union[str, Sequence[str], None] = "c2a1f4d8e9b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add task ownership and safely assign pre-ownership rows to the legacy user."""
    if not _has_column("background_tasks", "user_id"):
        op.add_column("background_tasks", sa.Column("user_id", sa.Integer(), nullable=True))
    op.execute("UPDATE background_tasks SET user_id = 1 WHERE user_id IS NULL")
    user_id_column = next(
        column for column in inspect(op.get_bind()).get_columns("background_tasks")
        if column["name"] == "user_id"
    )
    has_user_fk = _has_user_foreign_key()
    if user_id_column["nullable"] or not has_user_fk:
        with op.batch_alter_table("background_tasks", recreate="always") as batch_op:
            if user_id_column["nullable"]:
                batch_op.alter_column("user_id", existing_type=sa.Integer(), nullable=False)
            if not has_user_fk:
                batch_op.create_foreign_key(
                    "fk_background_tasks_user",
                    "users",
                    ["user_id"],
                    ["id"],
                )
    if not _has_index("background_tasks", "idx_background_tasks_user_status"):
        op.create_index(
            "idx_background_tasks_user_status",
            "background_tasks",
            ["user_id", "status", "created_at"],
        )


def downgrade() -> None:
    """Remove task ownership metadata."""
    if _has_index("background_tasks", "idx_background_tasks_user_status"):
        op.drop_index("idx_background_tasks_user_status", table_name="background_tasks")
    if _has_column("background_tasks", "user_id"):
        op.drop_column("background_tasks", "user_id")


def _has_column(table_name: str, column_name: str) -> bool:
    return column_name in {column["name"] for column in inspect(op.get_bind()).get_columns(table_name)}


def _has_index(table_name: str, index_name: str) -> bool:
    return index_name in {index["name"] for index in inspect(op.get_bind()).get_indexes(table_name)}


def _has_user_foreign_key() -> bool:
    return any(
        fk.get("referred_table") == "users" and fk.get("constrained_columns") == ["user_id"]
        for fk in inspect(op.get_bind()).get_foreign_keys("background_tasks")
    )
