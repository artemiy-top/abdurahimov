"""Подключение к PostgreSQL для API и миграций."""

import os

from sqlalchemy import URL, Engine, create_engine, make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError


def database_url() -> URL:
    """Привести адрес от sky-deploy к формату SQLAlchemy с драйвером Psycopg."""
    try:
        url = make_url(os.environ["DATABASE_URL"])
    except (KeyError, ArgumentError, ValueError):
        raise RuntimeError("Задайте корректный DATABASE_URL") from None
    if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"} or not url.database:
        raise RuntimeError("DATABASE_URL должен указывать на базу PostgreSQL")
    return url.set(drivername="postgresql+psycopg")


def create_db_engine() -> Engine:
    """Создать небольшой пул подключений на процесс приложения."""
    return create_engine(
        database_url(),
        pool_pre_ping=True,
        pool_size=4,
        max_overflow=2,
        pool_timeout=3,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )


def is_ready(engine: Engine) -> bool:
    """Проверить связь с БД без раскрытия параметров подключения."""
    try:
        with engine.connect() as connection:
            result: object = connection.exec_driver_sql("SELECT 1").scalar_one()
            return result == 1
    except SQLAlchemyError:
        return False
