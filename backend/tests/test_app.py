from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from sqlalchemy.exc import OperationalError

from app.database import database_url
from app.main import create_app
from tests.client import api_client


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+psycopg"])
def test_accept_database_url(scheme: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", f"{scheme}://localhost/protein?sslmode=require")
    url = database_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.database == "protein"
    assert url.query["sslmode"] == "require"


@pytest.mark.parametrize("value", [None, "", "sqlite:///test", "postgres://localhost"])
def test_reject_invalid_url(value: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    if value is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        database_url()


@pytest.mark.parametrize("ready", [True, False])
@pytest.mark.anyio
async def test_health(ready: bool, tmp_path: Path) -> None:
    with patch("app.main.create_db_engine") as factory:
        engine = factory.return_value
        if ready:
            query = engine.connect.return_value.__enter__.return_value.exec_driver_sql
            query.return_value.scalar_one.return_value = 1
        else:
            engine.connect.side_effect = OperationalError(None, None, Exception("internal"))
        async with api_client(create_app(tmp_path)) as client:
            response = await client.get("/api/health")
            assert response.status_code == (200 if ready else 503)
            assert response.headers["cache-control"] == "no-store"
            assert response.json() == {
                "ok": ready,
                "db": {"status": "connected" if ready else "unavailable"},
            }
        engine.dispose.assert_called_once()


@pytest.mark.anyio
async def test_frontend_does_not_mask_api_errors(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<main>Protein</main>", encoding="utf-8")
    with patch("app.main.create_db_engine", return_value=Mock()):
        async with api_client(create_app(tmp_path)) as client:
            for path in ("/", "/diary", "/reports"):
                assert (await client.get(path)).text == "<main>Protein</main>"
            missing = await client.get("/api/unknown")
            assert missing.status_code == 404
            assert missing.headers["content-type"] == "application/json"
