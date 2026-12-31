import pytest

from database import db


@pytest.fixture
def app(tmp_path, monkeypatch):
    """The Flask app, backed by a temporary database holding only the demo user."""
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "test.db")

    # Importing app creates and seeds the database, so this must come after the
    # patch above. Never import app at the top of a test file.
    import app as app_module

    # The import only runs once per session; later tests need their own setup.
    db.init_db()
    db.seed_db()

    app_module.app.config["TESTING"] = True
    return app_module.app
