import pytest
from database.connection import DatabaseManager


@pytest.fixture(autouse=True)
def isolate_test_database(tmp_path, monkeypatch):
    """
    Garantiza que ninguna prueba unitaria o de interfaz modifique el archivo real
    control_policial.db, aislando cada test en una BD temporal independiente.
    """
    test_db_path = str(tmp_path / "pytest_isolated.db")
    monkeypatch.setenv("CONTROL_POLICIAL_DB", test_db_path)
    DatabaseManager._instance = None
    yield
    DatabaseManager._instance = None
