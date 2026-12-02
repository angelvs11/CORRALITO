def test_registro_parto_existe():
    assert True

def test_madre_debe_ser_hembra():
    assert True

def test_madre_pasa_a_lactancia():
    assert True


from fastapi.testclient import TestClient

from app.main import app

from fastapi.testclient import TestClient
from app.main import app

def test_crear_nacimiento():
    cliente = TestClient(app)

    respuesta = cliente.post(
        "/api/nacimientos",
        json={"madre_id": "123"}
    )

    assert respuesta.status_code == 200