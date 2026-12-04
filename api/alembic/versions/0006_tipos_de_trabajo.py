"""Tipos de trabajo de la cola: `analyze` y `separation` (F3-T05).

`analysis_jobs.type` ya existía (default `analyze`), así que los trabajos viejos quedan como
`analyze` sin tocar datos. La migración hace dos cosas:

- CHECK de los valores válidos de `type`.
- Índice único parcial: una sola separación activa (`queued` o `running`) por canción, para que
  dos requests simultáneos no encolen la separación dos veces.

Bajarla (downgrade) con filas `separation` existentes las deja en la tabla sin el CHECK: un código
viejo, que no conoce el tipo, las tomaría como trabajos de análisis. Conviene borrarlas antes:
`DELETE FROM analysis_jobs WHERE type = 'separation'`.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

JOB_TYPES = "'analyze', 'separation'"
ACTIVE_SEPARATION = "type = 'separation' AND status IN ('queued', 'running')"
INDEX = "uq_analysis_jobs_active_separation"


def upgrade() -> None:
    op.create_check_constraint(
        op.f("ck_analysis_jobs_type_valid"), "analysis_jobs", f"type IN ({JOB_TYPES})"
    )
    op.create_index(
        INDEX,
        "analysis_jobs",
        ["song_id"],
        unique=True,
        postgresql_where=sa.text(ACTIVE_SEPARATION),
    )


def downgrade() -> None:
    op.drop_index(INDEX, table_name="analysis_jobs")
    op.drop_constraint(op.f("ck_analysis_jobs_type_valid"), "analysis_jobs", type_="check")
