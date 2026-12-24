"""Общий формат подготовленного каталога."""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

DATA = Path(__file__).with_name("data")
SIZE = 50_000
KINDS = {"sr": "basic", "fndds": "dish", "branded": "branded"}


def normalize(value: str) -> str:
    """Привести название или запрос к единой форме, сохранив границы слов."""
    folded = unicodedata.normalize("NFKC", value).casefold().replace("ё", "е")
    return " ".join(re.findall(r"[^\W_]+", folded))


@dataclass(frozen=True, slots=True)
class Product:
    source: str
    key: str
    record: str
    release: str
    name: str
    brand: str
    kcal: Decimal
    protein: Decimal
    fat: Decimal
    carbs: Decimal

    def valid(self) -> bool:
        """Проверить поля и диапазоны КБЖУ на 100 г до записи в PostgreSQL."""
        macros = (self.protein, self.fat, self.carbs)
        return (
            self.source in KINDS
            and self.key.isascii()
            and self.key.isdecimal()
            and self.record.isascii()
            and self.record.isdecimal()
            and bool(self.release)
            and bool(normalize(self.name))
            and (self.source != "branded" or bool(normalize(self.brand)))
            and self.kcal.is_finite()
            and 0 <= self.kcal <= 900
            and all(x.is_finite() and 0 <= x <= 100 for x in macros)
            and sum(macros) <= 101
        )

    def identity(self) -> tuple[str, str]:
        """Ключ для устранения одноимённых позиций с учётом бренда."""
        return normalize(self.brand), normalize(self.name)
