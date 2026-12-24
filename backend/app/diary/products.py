"""Чтение активной карточки для новой порции. Импорт выполняется отдельно."""

from collections import OrderedDict
from threading import Lock

from sqlalchemy import Connection, text

from app.diary.errors import DiaryError
from app.nutrition import Nutrients


class NutrientCache:
    """LRU одного процесса приложения. Блокировка не охватывает запросы в БД."""

    def __init__(self, capacity: int = 1024) -> None:
        if capacity < 1:
            raise ValueError("Размер кэша должен быть положительным")
        self.capacity = capacity
        self._data: OrderedDict[tuple[int, int], Nutrients] = OrderedDict()
        self._lock = Lock()

    def get(self, key: tuple[int, int]) -> Nutrients | None:
        with self._lock:
            value = self._data.get(key)
            if value is not None:
                self._data.move_to_end(key)
            return value

    def put(self, key: tuple[int, int], value: Nutrients) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            if len(self._data) > self.capacity:
                self._data.popitem(last=False)


CARD = text("""
    SELECT revision,active,original_name,name_ru,brand,kcal,protein,fat,carbs
    FROM products WHERE id=:id FOR SHARE
""")
HEADER = text("""
    SELECT revision,active,original_name,name_ru,brand
    FROM products WHERE id=:id FOR SHARE
""")


def snapshot(
    conn: Connection, product_id: int, revision: int, cache: NutrientCache | None
) -> tuple[str, Nutrients]:
    """Блокировать ревизию до сохранения порции даже при попадании в кэш."""
    params = {"id": product_id}
    key = (product_id, revision)
    values = cache.get(key) if cache else None
    row = conn.execute(CARD if values is None else HEADER, params).mappings().one_or_none()
    if row is None:
        raise DiaryError(404, "product_not_found", "Продукт не найден.")
    if not row["active"] or row["revision"] != revision:
        raise DiaryError(409, "product_changed", "Карточка изменилась. Выберите продукт заново.")
    name = str(row["name_ru"] or row["original_name"])
    if row["brand"]:
        name += f" · {row['brand']}"
    if values is None:
        values = Nutrients.from_row(row)
        if cache:
            cache.put(key, values)
    return name, values
