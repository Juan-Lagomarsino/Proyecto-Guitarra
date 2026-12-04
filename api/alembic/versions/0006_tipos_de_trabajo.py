"""Tipos de trabajo de la cola: `analyze` y `separation` (F3-T05).

`analysis_jobs.type` ya existía (default `analyze`), así que los trabajos viejos quedan como
`analyze` sin tocar datos; la migración solo cierra los valores válidos con un CHECK.

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

JOB_TYPES = "'analyze', 'separation'"


def upgrade() -> None:
    op.create_check_constraint(
        op.f("ck_analysis_jobs_type_valid"), "analysis_jobs", f"type IN ({JOB_TYPES})"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_analysis_jobs_type_valid"), "analysis_jobs", type_="check")
