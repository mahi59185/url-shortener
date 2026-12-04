from pathlib import Path

from sqlalchemy import URL, create_engine, event, inspect, text

from alembic import command
from alembic.config import Config
from app.db.session import get_session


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


def test_sqlite_application_session_enables_foreign_keys() -> None:
    session_generator = get_session()
    session = next(session_generator)
    try:
        foreign_keys_enabled = session.connection().exec_driver_sql(
            "PRAGMA foreign_keys"
        ).scalar_one()
        assert foreign_keys_enabled == 1
    finally:
        session_generator.close()


def test_sqlite_click_migration_indexes_and_cascades_on_physical_link_delete(
    tmp_path: Path, monkeypatch
) -> None:
    database_path = tmp_path / "click-migration.db"
    database_url = URL.create("sqlite", database=str(database_path)).render_as_string(
        hide_password=False
    )
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config("alembic.ini")
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "alembic")
    )
    command.upgrade(config, "head")

    engine = create_engine(database_url)
    event.listen(
        engine,
        "connect",
        lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"),
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO users (email, password_hash) "
                "VALUES ('click-owner@example.test', 'not-a-real-password-hash')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO links (user_id, short_code, original_url) "
                "VALUES (1, 'Click01', 'https://click.example')"
            )
        )
        connection.execute(text("INSERT INTO clicks (link_id) VALUES (1)"))

    inspector = inspect(engine)
    click_columns = {column["name"]: column for column in inspector.get_columns("clicks")}
    assert {"id", "link_id", "clicked_at", "referrer", "user_agent"} <= set(click_columns)
    assert click_columns["referrer"]["type"].length == 2048
    assert click_columns["user_agent"]["type"].length == 1024
    indexes = inspector.get_indexes("clicks")
    assert any(
        index["name"] == "ix_clicks_link_id_clicked_at"
        and index["column_names"] == ["link_id", "clicked_at"]
        for index in indexes
    )
    foreign_keys = inspector.get_foreign_keys("clicks")
    assert any(
        foreign_key["referred_table"] == "links"
        and foreign_key["options"].get("ondelete") == "CASCADE"
        for foreign_key in foreign_keys
    )

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM links WHERE id = 1"))
        remaining_clicks = connection.execute(
            text("SELECT COUNT(*) FROM clicks")
        ).scalar_one()
    assert remaining_clicks == 0

    command.downgrade(config, "002_users_auth")
    assert "clicks" not in inspect(engine).get_table_names()
    engine.dispose()
