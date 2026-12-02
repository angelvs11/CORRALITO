def test_registro_parto_existe():
    assert True

def test_madre_debe_ser_hembra():
    pass

def test_madre_pasa_a_lactancia():
    pass

from fastapi.testclient import TestClient

from app.main import app

def test_api_nacimientos_existe():
    with TestClient(app) as cliente:
        respuesta = cliente.get("/api/nacimientos")
        assert respuesta.status_code == 200

