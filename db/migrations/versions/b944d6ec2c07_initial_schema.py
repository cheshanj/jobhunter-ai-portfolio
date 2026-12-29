"""initial_schema

Revision ID: b944d6ec2c07
Revises:
Create Date: 2026-05-27

Applies two meaningful schema changes on top of the existing SQLite database:
1. Drops the three deprecated raw_jobs columns (is_bookmarked, viewed_at, applied).
2. Adds FK constraints on applied_jobs for tailored_resume_id / cover_letter_id.

All other changes detected by autogenerate (REAL→Float type labels, nullable flags
on INTEGER PKs) are SQLite no-ops and are intentionally omitted to keep the migration
concise and reversible.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision: str = 'b944d6ec2c07'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Drop deprecated raw_jobs columns and wire FK constraints added in _migrate()."""
    bind = op.get_bind()
    if bind.dialect.name == 'sqlite':
        op.execute('DROP TABLE IF EXISTS _alembic_tmp_raw_jobs')
        for column_name in ('is_bookmarked', 'viewed_at', 'applied'):
            if _has_column('raw_jobs', column_name):
                op.execute(f'ALTER TABLE raw_jobs DROP COLUMN "{column_name}"')
        return

    # Drop the three deprecated columns from raw_jobs
    with op.batch_alter_table('raw_jobs', schema=None) as batch_op:
        batch_op.drop_column('is_bookmarked')
        batch_op.drop_column('viewed_at')
        batch_op.drop_column('applied')

    # Add FK constraints for tailored_resume_id and cover_letter_id on applied_jobs
    # (these columns already exist from _migrate(); we just formalise the constraints)
    with op.batch_alter_table('applied_jobs', schema=None) as batch_op:
        batch_op.create_foreign_key(
            'fk_applied_jobs_tailored_resume', 'tailored_resumes', ['tailored_resume_id'], ['id']
        )
        batch_op.create_foreign_key(
            'fk_applied_jobs_cover_letter', 'cover_letters', ['cover_letter_id'], ['id']
        )


def downgrade() -> None:
    """Restore deprecated columns and remove FK constraints."""
    bind = op.get_bind()
    if bind.dialect.name == 'sqlite':
        if not _has_column('raw_jobs', 'applied'):
            op.execute("ALTER TABLE raw_jobs ADD COLUMN applied INTEGER DEFAULT 0")
        if not _has_column('raw_jobs', 'viewed_at'):
            op.execute("ALTER TABLE raw_jobs ADD COLUMN viewed_at TEXT")
        if not _has_column('raw_jobs', 'is_bookmarked'):
            op.execute("ALTER TABLE raw_jobs ADD COLUMN is_bookmarked INTEGER DEFAULT 0")
        return

    with op.batch_alter_table('applied_jobs', schema=None) as batch_op:
        batch_op.drop_constraint('fk_applied_jobs_cover_letter', type_='foreignkey')
        batch_op.drop_constraint('fk_applied_jobs_tailored_resume', type_='foreignkey')

    with op.batch_alter_table('raw_jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('applied', sa.INTEGER(), server_default=sa.text('0'), nullable=True))
        batch_op.add_column(sa.Column('viewed_at', sa.TEXT(), nullable=True))
        batch_op.add_column(sa.Column('is_bookmarked', sa.INTEGER(), server_default=sa.text('0'), nullable=True))


def _has_column(table_name: str, column_name: str) -> bool:
    return column_name in {column['name'] for column in inspect(op.get_bind()).get_columns(table_name)}
