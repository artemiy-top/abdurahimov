"""Календарные отчёты по сохранённым снимкам порций."""

from datetime import date, timedelta
from typing import TypedDict

from sqlalchemy import Connection, text

from app.diary.errors import DiaryError
from app.nutrition import ZERO, Nutrients, Values, values

MAX_DAYS = 366


class ReportDay(TypedDict):
    date: date
    total: Values


Report = TypedDict("Report", {"from": date, "to": date, "days": list[ReportDay], "total": Values})


def read_report(conn: Connection, owner: int, start: date, end: date) -> Report:
    """Прочитать только свой дневник и включить в итог обе границы периода."""
    count = (end - start).days + 1
    if count < 1:
        raise DiaryError(422, "invalid_range", "Дата окончания раньше даты начала.", "to")
    if count > MAX_DAYS:
        raise DiaryError(422, "range_too_long", f"Выберите не более {MAX_DAYS} дней.", "to")

    # Умножение numeric на 0.01 сохраняет все разряды без округления при делении.
    rows = conn.execute(
        text("""
        SELECT eaten_on, sum(kcal*grams)*0.01 AS kcal,
               sum(protein*grams)*0.01 AS protein,
               sum(fat*grams)*0.01 AS fat,
               sum(carbs*grams)*0.01 AS carbs
        FROM entries
        WHERE diary_id=:owner AND eaten_on BETWEEN :start AND :end
        GROUP BY eaten_on
    """),
        dict(owner=owner, start=start, end=end),
    ).mappings()
    totals = {row["eaten_on"]: Nutrients.from_row(row) for row in rows}
    days = []
    for offset in range(count):
        day = start + timedelta(days=offset)
        days.append(ReportDay(date=day, total=values(totals.get(day, ZERO))))
    return {"from": start, "to": end, "days": days, "total": values(sum(totals.values(), ZERO))}
