"""Проверка данных входа и хеширование паролей."""

import re
import secrets
from functools import cache
from typing import Annotated

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

HASHER = PasswordHasher(type=Type.ID, memory_cost=32768, time_cost=3, parallelism=1)
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
LOCAL = re.compile(r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:[.][a-z0-9!#$%&'*+/=?^_`{|}~-]+)*")


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Annotated[str, Field(max_length=254, json_schema_extra={"format": "email"})]
    password: Annotated[SecretStr, Field(min_length=1, max_length=128)]

    @field_validator("email")
    @classmethod
    def normalize(cls, value: str) -> str:
        """Адрес используется как регистронезависимый идентификатор."""
        local, _, domain = value.strip().lower().partition("@")
        try:
            domain = domain.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValueError("Некорректный домен") from exc
        labels = domain.split(".")
        if (
            len(local) > 64
            or not LOCAL.fullmatch(local)
            or len(labels) < 2
            or not all(LABEL.fullmatch(s) for s in labels)
            or len(local) + len(domain) > 253
        ):
            raise ValueError("Некорректный email")
        return f"{local}@{domain}"


class Registration(Credentials):
    password: Annotated[SecretStr, Field(min_length=15, max_length=128)]

    @field_validator("password")
    @classmethod
    def not_blank(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("Пустой пароль")
        return value


@cache
def dummy_hash() -> str:
    """Не пропускать дорогую проверку при отсутствии аккаунта."""
    return HASHER.hash(secrets.token_bytes(32))


def matches(stored: str | None, password: SecretStr) -> bool:
    try:
        return (
            HASHER.verify(stored or dummy_hash(), password.get_secret_value())
            and stored is not None
        )
    except VerifyMismatchError:
        return False
