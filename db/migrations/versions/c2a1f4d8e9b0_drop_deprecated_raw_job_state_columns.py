"""drop_deprecated_raw_job_state_columns

Revision ID: c2a1f4d8e9b0
Revises: b944d6ec2c07
Create Date: 2026-05-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = 'c2a1f4d8e9b0'
down_revision: Union[str, Sequence[str], None] = 'b944d6ec2c07'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Remove raw job state columns now owned by per-user state tables."""
    for column_name in ('is_bookmarked', 'viewed_at', 'applied'):
        if _has_column('raw_jobs', column_name):
            if op.get_bind().dialect.name == 'sqlite':
                op.execute(f'ALTER TABLE raw_jobs DROP COLUMN "{column_name}"')
            else:
                op.drop_column('raw_jobs', column_name)


def downgrade() -> None:
    """Restore deprecated raw job state columns."""
    if not _has_column('raw_jobs', 'applied'):
        op.add_column('raw_jobs', sa.Column('applied', sa.INTEGER(), server_default=sa.text('0'), nullable=True))
    if not _has_column('raw_jobs', 'viewed_at'):
        op.add_column('raw_jobs', sa.Column('viewed_at', sa.TEXT(), nullable=True))
    if not _has_column('raw_jobs', 'is_bookmarked'):
        op.add_column('raw_jobs', sa.Column('is_bookmarked', sa.INTEGER(), server_default=sa.text('0'), nullable=True))


def _has_column(table_name: str, column_name: str) -> bool:
    return column_name in {column['name'] for column in inspect(op.get_bind()).get_columns(table_name)}
