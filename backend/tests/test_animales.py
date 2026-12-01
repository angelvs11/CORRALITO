"""Pruebas de ficha individual del animal, edad, SINIIGA unico y parentesco (CORE-06)."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.main import app
from app.models.animal import Animal
from app.services.animal_service import asegurar_catalogo_razas, calcular_edad_meses_dias
from app.services.auth_service import registrar_usuario


@pytest.fixture()
def cliente_y_db():
    """Crea un TestClient con BD SQLite en memoria aislada por prueba."""
    engine = create_engine(
        'sqlite://',
        connect_args={'check_same_thread': False},
        poolclass=StaticPool,
        execution_options={'schema_translate_map': {ESQUEMA: None}},
    )
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    sesion = TestingSession()

    def override_get_db():
        try:
            yield sesion
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as cliente:
        yield cliente, sesion
    app.dependency_overrides.clear()
    sesion.close()


def test_calculo_edad_en_meses_y_dias():
    meses, dias, texto = calcular_edad_meses_dias(
        fecha_nacimiento=date(2025, 9, 18),
        referencia=date(2026, 11, 30),
    )
    assert meses == 14
    assert dias == 12
    assert texto == '14 meses y 12 dias'

    m2, d2, t2 = calcular_edad_meses_dias(
        fecha_nacimiento=date(2026, 11, 10),
        referencia=date(2026, 11, 30),
    )
    assert m2 == 0
    assert d2 == 20
    assert t2 == '0 meses y 20 dias'


def test_alta_vista_y_edicion_ficha_mobile_rosa_y_azul(cliente_y_db):
    cliente, sesion = cliente_y_db
    razas = asegurar_catalogo_razas(sesion)
    nombres_razas = {r.nombre for r in razas}
    assert {
        'Dorper', 'Pelifolk', 'Pelibuey', 'Katahdin',
        'Blackbelly', 'Suffolk', 'Charollais', 'Hampshire', 'Dorset',
    } <= nombres_razas

    pelifolk = next(r for r in razas if r.nombre == 'Pelifolk')
    dorper = next(r for r in razas if r.nombre == 'Dorper')

    registrar_usuario(
        sesion,
        nombre='Samuel Gonzalez',
        correo='samuel@corralito.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho La Esperanza',
    )
    cliente.post('/auth/login', data={'correo': 'samuel@corralito.mx', 'contrasena': 'Password123!'})

    # 1. Alta de una hembra (madre) con foto, SINIIGA 484..., criador, propietario y campeonatos
    fecha_nac_madre = date.today() - timedelta(days=400)
    resp_alta_h = cliente.post(
        '/animales/nuevo',
        data={
            'folio': '0142',
            'arete': '8841',
            'siniiga': '484000088410',
            'raza_id': str(pelifolk.raza_id),
            'sexo': 'hembra',
            'color': 'Blanco',
            'fecha_nacimiento': fecha_nac_madre.isoformat(),
            'madre_id': '',
            'padre_id': '',
            'motivo_ingreso': 'compra',
            'criador': 'Genetica Jalisco',
            'propietario': 'Samuel Gonzalez',
            'campeonatos': 'Campeona Nacional Pelifolk 2026',
        },
        files={'foto': ('borrega.jpg', b'fake-image-bytes', 'image/jpeg')},
        follow_redirects=False,
    )
    assert resp_alta_h.status_code == 303
    ruta_ficha_h = resp_alta_h.headers['location']
    assert ruta_ficha_h.startswith('/animales/')

    # 2. Vista de ficha hembra: encabezado rosa con texto HEMBRA, edad calculada, foto y datos
    vista_h = cliente.get(ruta_ficha_h)
    assert vista_h.status_code == 200
    assert 'encabezado-hembra' in vista_h.text
    assert '♀ HEMBRA' in vista_h.text
    assert '0142' in vista_h.text
    assert '484000088410' in vista_h.text
    assert 'Pelifolk' in vista_h.text
    assert 'Externo / Desconocido' in vista_h.text
    assert 'Genetica Jalisco' in vista_h.text
    assert 'Samuel Gonzalez' in vista_h.text
    assert 'Campeona Nacional Pelifolk 2026' in vista_h.text
    assert '/static/uploads/animales/' in vista_h.text
    assert 'mes' in vista_h.text and 'dia' in vista_h.text

    # Limpiar archivo temporal creado en static/uploads/animales
    animal_h = sesion.query(Animal).filter(Animal.folio == '0142').first()
    if animal_h and animal_h.foto_url:
        from pathlib import Path
        foto_path = Path(__file__).resolve().parents[1] / 'app' / animal_h.foto_url.lstrip('/')
        if foto_path.exists():
            foto_path.unlink()

    # 3. Alta de un macho -> encabezado azul con texto MACHO
    resp_alta_m = cliente.post(
        '/api/animales',
        json={
            'folio': '0087',
            'arete': '8512',
            'siniiga': '484000085120',
            'raza_id': str(dorper.raza_id),
            'sexo': 'macho',
            'color': 'Cabeza negra',
            'fecha_nacimiento': (date.today() - timedelta(days=500)).isoformat(),
            'motivo_ingreso': 'nacimiento',
            'criador': 'Rancho La Esperanza',
            'propietario': 'Samuel Gonzalez',
        },
    )
    assert resp_alta_m.status_code == 201
    macho_id = resp_alta_m.json()['animal_id']

    vista_m = cliente.get(f'/animales/{macho_id}')
    assert vista_m.status_code == 200
    assert 'encabezado-macho' in vista_m.text
    assert '♂ MACHO' in vista_m.text

    # 4. Edicion de ficha desde celular
    edicion = cliente.post(
        f'/animales/{macho_id}/editar',
        data={
            'folio': '0087',
            'arete': '8512',
            'siniiga': '484000085120',
            'raza_id': str(dorper.raza_id),
            'sexo': 'macho',
            'color': 'Cabeza negra',
            'fecha_nacimiento': (date.today() - timedelta(days=500)).isoformat(),
            'motivo_ingreso': 'transferencia',
            'criador': 'Rancho La Esperanza',
            'propietario': 'Samuel Gonzalez Lopez',
            'campeonatos': 'Gran Campeon Dorper',
        },
        follow_redirects=False,
    )
    assert edicion.status_code == 303
    vista_m_upd = cliente.get(f'/animales/{macho_id}')
    assert 'Samuel Gonzalez Lopez' in vista_m_upd.text
    assert 'Gran Campeon Dorper' in vista_m_upd.text


def test_dos_ranchos_pueden_repetir_folio_sin_chocar(cliente_y_db):
    cliente, sesion = cliente_y_db
    registrar_usuario(
        sesion,
        nombre='Productor Uno',
        correo='uno@rancho.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho Uno',
    )
    registrar_usuario(
        sesion,
        nombre='Productor Dos',
        correo='dos@rancho.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho Dos',
    )

    # Productor Uno crea folio '001'
    cliente.post('/api/auth/login', json={'correo': 'uno@rancho.mx', 'contrasena': 'Password123!'})
    r1 = cliente.post('/api/animales', json={'folio': '001', 'sexo': 'hembra'})
    assert r1.status_code == 201
    id_1 = r1.json()['animal_id']
    cliente.post('/api/auth/logout')

    # Productor Dos tambien crea folio '001' -> 201 Created sin chocar
    cliente.post('/api/auth/login', json={'correo': 'dos@rancho.mx', 'contrasena': 'Password123!'})
    r2 = cliente.post('/api/animales', json={'folio': '001', 'sexo': 'macho'})
    assert r2.status_code == 201
    id_2 = r2.json()['animal_id']
    assert id_1 != id_2


def test_validaciones_siniiga_unico_y_madre_debe_ser_hembra(cliente_y_db):
    cliente, sesion = cliente_y_db
    registrar_usuario(
        sesion,
        nombre='Samuel Valida',
        correo='valida@rancho.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho Validacion',
    )
    cliente.post('/api/auth/login', json={'correo': 'valida@rancho.mx', 'contrasena': 'Password123!'})

    # 1. SINIIGA sin prefijo 484 se rechaza
    bad_prefix = cliente.post(
        '/api/animales',
        json={'folio': 'A1', 'sexo': 'hembra', 'siniiga': '1234567890'},
    )
    assert bad_prefix.status_code == 400
    assert '484' in bad_prefix.json()['detail']

    # 2. Alta de un macho con SINIIGA valido 484000000111
    macho_resp = cliente.post(
        '/api/animales',
        json={'folio': 'M-01', 'sexo': 'macho', 'siniiga': '484000000111'},
    )
    assert macho_resp.status_code == 201
    macho_id = macho_resp.json()['animal_id']

    # 3. Intentar registrar otro animal con el MISMO SINIIGA -> rechazado
    dup_siniiga = cliente.post(
        '/api/animales',
        json={'folio': 'H-01', 'sexo': 'hembra', 'siniiga': '484000000111'},
    )
    assert dup_siniiga.status_code == 400
    assert 'siniiga' in dup_siniiga.json()['detail'].lower()

    # 4. Intentar asignar un MACHO como madre_id -> rechazado ("La madre seleccionada debe ser hembra")
    madre_macho = cliente.post(
        '/api/animales',
        json={
            'folio': 'CRIA-01',
            'sexo': 'hembra',
            'madre_id': macho_id,
        },
    )
    assert madre_macho.status_code == 400
    assert 'hembra' in madre_macho.json()['detail'].lower()

    # 5. Alta valida de una hembra y luego una cria con madre hembra y padre macho -> 201 Created
    hembra_resp = cliente.post(
        '/api/animales',
        json={'folio': 'H-01', 'sexo': 'hembra', 'siniiga': '484000000222'},
    )
    assert hembra_resp.status_code == 201
    hembra_id = hembra_resp.json()['animal_id']

    cria_ok = cliente.post(
        '/api/animales',
        json={
            'folio': 'CRIA-01',
            'sexo': 'hembra',
            'madre_id': hembra_id,
            'padre_id': macho_id,
            'motivo_ingreso': 'nacimiento',
        },
    )
    assert cria_ok.status_code == 201
    assert cria_ok.json()['madre_id'] == hembra_id
    assert cria_ok.json()['padre_id'] == macho_id
