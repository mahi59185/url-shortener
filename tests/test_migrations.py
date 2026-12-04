from pathlib import Path

from sqlalchemy import URL, create_engine, inspect, text

from alembic import command
from alembic.config import Config


def test_sqlite_auth_migration_preserves_legacy_links_and_downgrades(
    tmp_path: Path, monkeypatch
) -> None:
    database_path = tmp_path / "auth-migration.db"
    database_url = URL.create("sqlite", database=str(database_path)).render_as_string(
        hide_password=False
    )
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "alembic")
    )

    command.upgrade(config, "001_create_links")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO links "
                "(short_code, original_url, created_at, is_active) "
                "VALUES ('Legacy1', 'https://legacy.example', CURRENT_TIMESTAMP, 1)"
            )
        )
    command.upgrade(config, "head")

    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (email, password_hash) "
                "VALUES ('owned@example.test', 'not-a-real-password-hash')"
            )
        )
        owner_id = connection.execute(
            text("SELECT id FROM users WHERE email = 'owned@example.test'")
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO links "
                "(user_id, short_code, original_url, created_at, is_active) "
                "VALUES (:user_id, 'Owned01', 'https://owned.example', CURRENT_TIMESTAMP, 1)"
            ),
            {"user_id": owner_id},
        )

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT short_code, user_id FROM links ORDER BY short_code")
        ).all()
        assert [(row.short_code, row.user_id is None) for row in rows] == [
            ("Legacy1", True),
            ("Owned01", False),
        ]
    assert "users" in inspect(engine).get_table_names()
    foreign_keys = inspect(engine).get_foreign_keys("links")
    assert any(item["referred_table"] == "users" for item in foreign_keys)

    command.downgrade(config, "001_create_links")

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT short_code, user_id FROM links ORDER BY short_code")
        ).all()
        assert [(row.short_code, row.user_id) for row in rows] == [
            ("Legacy1", None),
            ("Owned01", None),
        ]
    assert "users" not in inspect(engine).get_table_names()
    assert inspect(engine).get_foreign_keys("links") == []
    engine.dispose()
