from decimal import Decimal as D

import pytest

from app.diary.errors import DiaryError
from app.diary.guest import CreationLimit
from app.diary.products import NutrientCache
from app.nutrition import ZERO, Nutrients, grams


@pytest.mark.parametrize(
    "value", ["", " ", "0", "-1", "1.0000", "0.000", "1000000", "1e3", "NaN", "1,5", "текст", "2\n"]
)
def test_invalid_weight(value: str) -> None:
    with pytest.raises(ValueError):
        grams(value)


def test_precision() -> None:
    n = Nutrients(D("0.00001"), D("0.04"), D("2.55555"), D("8"))
    assert n.portion(grams("0.001")).kcal == D("0.0000000001")
    assert n.portion(grams("999999.999")).carbs == D("79999.99992")
    assert n.portion(grams("125.5")).fat == D("3.20721525")
    assert sum([n, n], ZERO).protein == D("0.08")


def test_lru() -> None:
    cache = NutrientCache(2)
    cache.put((1, 1), ZERO)
    cache.put((2, 1), ZERO)
    assert cache.get((1, 1)) == ZERO
    cache.put((1, 2), ZERO)
    assert cache.get((2, 1)) is None
    assert cache.get((1, 1)) == cache.get((1, 2)) == ZERO
    with pytest.raises(ValueError):
        NutrientCache(0)


def test_creation_limit() -> None:
    limit = CreationLimit()
    for _ in range(30):
        limit.check("a")
    with pytest.raises(DiaryError) as err:
        limit.check("a")
    assert err.value.status == 429
    limit.check("b")
