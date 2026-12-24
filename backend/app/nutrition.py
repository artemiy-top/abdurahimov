"""Точные значения КБЖУ. Округление выполняется только при отображении."""

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import TypedDict

from sqlalchemy import RowMapping

WEIGHT = r"^([1-9][0-9]{0,5}([.][0-9]{1,3})?|0[.](?:[1-9][0-9]{0,2}|0[1-9][0-9]?|00[1-9]))$"


def grams(value: str) -> Decimal:
    """Принять десятичный вес до 999999,999 г без округления в numeric(9,3)."""
    if not re.fullmatch(WEIGHT, value):
        raise ValueError("Вес должен быть от 0,001 до 999999,999 г, до трёх знаков после запятой.")
    return Decimal(value)


@dataclass(frozen=True, slots=True)
class Nutrients:
    kcal: Decimal
    protein: Decimal
    fat: Decimal
    carbs: Decimal

    @classmethod
    def from_row(cls, row: RowMapping) -> "Nutrients":
        return cls(row["kcal"], row["protein"], row["fat"], row["carbs"])

    def portion(self, grams: Decimal) -> "Nutrients":
        factor = grams / 100
        return Nutrients(
            self.kcal * factor, self.protein * factor, self.fat * factor, self.carbs * factor
        )

    def __add__(self, other: "Nutrients") -> "Nutrients":
        return Nutrients(
            self.kcal + other.kcal,
            self.protein + other.protein,
            self.fat + other.fat,
            self.carbs + other.carbs,
        )


ZERO = Nutrients(*(Decimal(0) for _ in range(4)))


class Values(TypedDict):
    kcal: str
    protein: str
    fat: str
    carbs: str


def decimal_string(value: Decimal) -> str:
    return format(value.normalize(), "f")


def values(n: Nutrients) -> Values:
    """Одинаковое представление десятичных чисел в каталоге и дневнике."""
    return Values(
        kcal=decimal_string(n.kcal),
        protein=decimal_string(n.protein),
        fat=decimal_string(n.fat),
        carbs=decimal_string(n.carbs),
    )
