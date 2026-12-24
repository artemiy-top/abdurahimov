"""Миграции выполняются только с подключением к выбранной PostgreSQL."""

from alembic import context
from sqlalchemy import create_engine, pool

from app.database import database_url

engine = create_engine(database_url(), poolclass=pool.NullPool, connect_args={"connect_timeout": 5})
with engine.begin() as connection:
    # Несколько одновременно запущенных контейнеров применяют ревизии по очереди.
    connection.exec_driver_sql("SELECT pg_advisory_xact_lock(73510482)")
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
