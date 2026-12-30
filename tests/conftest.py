import pytest

from app import create_app
from extensions import db


@pytest.fixture
def app(tmp_path):
    database_path = (tmp_path / "arena-test.db").as_posix()
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-only-session-secret",
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{database_path}",
        "TEST_ADMIN_USERNAME": "director",
        "TEST_ADMIN_PASSWORD": "test-admin-password-2026",
        "MAX_PLAYERS": 50,
        "RACE_WORD_COUNT": 40,
        # Preserve compatibility with the existing MCQ race integration test.
        "ENABLE_RACE_MCQS": True,
        "INCORRECT_PENALTY": 10,
        "MCQ_WRONG_PENALTY": 15,
    })
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()
