"""Pruebas de genealogia bidireccional (madre <-> crias <-> semental) y arbol de 3 generaciones (CORE-08)."""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.main import app
from app.models.animal import Animal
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


def test_navegacion_bidireccional_madre_crias_semental(cliente_y_db):
    cliente, sesion = cliente_y_db
    prod = registrar_usuario(
        sesion,
        nombre='Samuel Gonzalez',
        correo='samuel@corralito.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho La Esperanza',
    )
    rancho_id = prod.rancho_id

    madre = Animal(
        rancho_id=rancho_id,
        folio='M-100',
        arete='8100',
        sexo='hembra',
        fecha_nacimiento=date(2024, 3, 1),
    )
    semental = Animal(
        rancho_id=rancho_id,
        folio='S-200',
        arete='8200',
        sexo='macho',
        fecha_nacimiento=date(2023, 8, 15),
    )
    sesion.add_all([madre, semental])
    sesion.flush()

    cria = Animal(
        rancho_id=rancho_id,
        folio='C-301',
        arete='8301',
        sexo='hembra',
        fecha_nacimiento=date(2026, 10, 10),
        madre_id=madre.animal_id,
        padre_id=semental.animal_id,
    )
    sesion.add(cria)
    sesion.commit()

    cliente.post('/auth/login', data={'correo': 'samuel@corralito.mx', 'contrasena': 'Password123!'})

    # 1. Desde la ficha de la cria se navega a la madre y al semental
    ficha_cria = cliente.get(f'/animales/{cria.animal_id}')
    assert ficha_cria.status_code == 200
    assert f'/animales/{madre.animal_id}' in ficha_cria.text
    assert f'/animales/{semental.animal_id}' in ficha_cria.text
    assert 'M-100' in ficha_cria.text
    assert 'S-200' in ficha_cria.text

    # 2. Desde la ficha de la madre se ve la lista de crias y se navega de vuelta a la cria
    ficha_madre = cliente.get(f'/animales/{madre.animal_id}')
    assert ficha_madre.status_code == 200
    assert 'Crias registradas (1)' in ficha_madre.text
    assert f'/animales/{cria.animal_id}' in ficha_madre.text
    assert 'C-301' in ficha_madre.text
    assert 'S-200' in ficha_madre.text

    # 3. Desde la ficha del semental tambien se ve la lista de crias y se navega a la cria
    ficha_semental = cliente.get(f'/animales/{semental.animal_id}')
    assert ficha_semental.status_code == 200
    assert 'Crias registradas (1)' in ficha_semental.text
    assert f'/animales/{cria.animal_id}' in ficha_semental.text
    assert 'C-301' in ficha_semental.text
    assert 'M-100' in ficha_semental.text


def test_arbol_tres_generaciones_y_progenitores_externos(cliente_y_db):
    cliente, sesion = cliente_y_db
    prod = registrar_usuario(
        sesion,
        nombre='Samuel Genealogia',
        correo='gen@corralito.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho El Pedregal',
    )
    rancho_id = prod.rancho_id

    # Bisabuelos (3a generacion): 2 internos + 2 externos por texto en abuelos
    bisabuelo_pp = Animal(
        rancho_id=rancho_id,
        folio='BIS-01',
        arete='1001',
        sexo='macho',
    )
    bisabuela_pp = Animal(
        rancho_id=rancho_id,
        folio='BIS-02',
        arete='1002',
        sexo='hembra',
    )
    sesion.add_all([bisabuelo_pp, bisabuela_pp])
    sesion.flush()

    # Abuelos (2a generacion):
    # - Abuelo paterno en rancho (con bisabuelos internos)
    # - Abuela paterna en rancho (con bisabuelos externos por nombre/folio)
    abuelo_pat = Animal(
        rancho_id=rancho_id,
        folio='ABU-P1',
        arete='2001',
        sexo='macho',
        padre_id=bisabuelo_pp.animal_id,
        madre_id=bisabuela_pp.animal_id,
    )
    abuela_pat = Animal(
        rancho_id=rancho_id,
        folio='ABU-P2',
        arete='2002',
        sexo='hembra',
        padre_externo='Semental Externo Dorper #901',
        madre_externa='Oveja Externa #902',
    )
    sesion.add_all([abuelo_pat, abuela_pat])
    sesion.flush()

    # Padres (1a generacion):
    # - Padre (semental) en rancho
    # - Madre externa (no registrada en el rancho, capturada con nombre/folio externo)
    padre = Animal(
        rancho_id=rancho_id,
        folio='PAD-01',
        arete='3001',
        sexo='macho',
        padre_id=abuelo_pat.animal_id,
        madre_id=abuela_pat.animal_id,
    )
    sesion.add(padre)
    sesion.flush()

    ejemplar = Animal(
        rancho_id=rancho_id,
        folio='EJE-01',
        arete='4001',
        siniiga='484000004001',
        sexo='hembra',
        padre_id=padre.animal_id,
        madre_externa='Borrega Externa Pelibuey #777 - Rancho Los Altos',
    )
    sesion.add(ejemplar)
    sesion.commit()

    cliente.post('/auth/login', data={'correo': 'gen@corralito.mx', 'contrasena': 'Password123!'})

    # 1. API JSON devuelve las 3 generaciones completas (2 padres, 4 abuelos, 8 bisabuelos)
    resp_api = cliente.get(f'/api/animales/{ejemplar.animal_id}/genealogia')
    assert resp_api.status_code == 200
    data = resp_api.json()
    assert data['generaciones'] == 3
    assert len(data['padres']) == 2
    assert len(data['abuelos']) == 4
    assert len(data['bisabuelos']) == 8

    # Padre interno navegable y madre externa con su nombre/folio
    assert data['padres'][0]['etiqueta_principal'] == 'Folio PAD-01'
    assert data['padres'][0]['navegable'] is True
    assert data['padres'][1]['tipo'] == 'externo'
    assert data['padres'][1]['etiqueta_principal'] == 'Borrega Externa Pelibuey #777 - Rancho Los Altos'
    assert data['padres'][1]['navegable'] is False

    # Abuelos y bisabuelos presentes
    folios_abuelos = [a['etiqueta_principal'] for a in data['abuelos']]
    assert 'Folio ABU-P1' in folios_abuelos
    assert 'Folio ABU-P2' in folios_abuelos

    etiquetas_bis = [b['etiqueta_principal'] for b in data['bisabuelos']]
    assert 'Folio BIS-01' in etiquetas_bis
    assert 'Folio BIS-02' in etiquetas_bis
    assert 'Semental Externo Dorper #901' in etiquetas_bis
    assert 'Oveja Externa #902' in etiquetas_bis

    # 2. Pantalla HTML mobile-first muestra certificado de 3 generaciones y progenitores externos
    html = cliente.get(f'/animales/{ejemplar.animal_id}/genealogia')
    assert html.status_code == 200
    assert 'Certificado de registro' in html.text
    assert '1ª Generacion' in html.text
    assert '2ª Generacion' in html.text
    assert '3ª Generacion' in html.text
    assert 'Folio PAD-01' in html.text
    assert 'Borrega Externa Pelibuey #777 - Rancho Los Altos' in html.text
    assert 'Folio ABU-P1' in html.text
    assert 'Folio BIS-01' in html.text
    assert 'Semental Externo Dorper #901' in html.text


def test_alta_animal_con_progenitores_externos_en_formulario(cliente_y_db):
    cliente, sesion = cliente_y_db
    registrar_usuario(
        sesion,
        nombre='Samuel Form',
        correo='form@corralito.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho San Jose',
    )
    cliente.post('/auth/login', data={'correo': 'form@corralito.mx', 'contrasena': 'Password123!'})

    alta = cliente.post(
        '/animales/nuevo',
        data={
            'folio': 'EXT-01',
            'sexo': 'macho',
            'madre_id': '',
            'madre_externa': 'Oveja Fundadora #12',
            'padre_id': '',
            'padre_externo': 'Semental Importado #88',
        },
        follow_redirects=False,
    )
    assert alta.status_code == 303
    ruta_ficha = alta.headers['location']

    ficha = cliente.get(ruta_ficha)
    assert ficha.status_code == 200
    assert 'Oveja Fundadora #12' in ficha.text
    assert 'Semental Importado #88' in ficha.text
