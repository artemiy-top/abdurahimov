"""Триграммный индекс каталога, если хостинг поддерживает pg_trgm."""

import logging

from alembic import op
from sqlalchemy.exc import DBAPIError

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    conn = op.get_bind()
    installed = conn.exec_driver_sql(
        "SELECT EXISTS(SELECT FROM pg_extension WHERE extname='pg_trgm')"
    ).scalar_one()
    if not installed:
        try:
            with conn.begin_nested():
                conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) not in {"42501", "0A000", "58P01"}:
                raise
            logging.getLogger("alembic").warning("pg_trgm недоступен. Поиск без GIN")
            return
    conn.exec_driver_sql("CREATE INDEX terms_trgm ON product_terms USING gin (term gin_trgm_ops)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS terms_trgm")
