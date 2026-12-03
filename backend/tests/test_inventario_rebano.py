"""Pruebas de inventario del rebano: Hembras, Sementales, Crias, filtros y 500 animales (CORE-07)."""
import time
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
from app.models.corral import Corral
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


def test_tres_pestanas_contadores_y_solo_animales_activos(cliente_y_db):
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

    lote_norte = Corral(rancho_id=rancho_id, nombre='Lote Norte')
    lote_sur = Corral(rancho_id=rancho_id, nombre='Lote Sur')
    sesion.add_all([lote_norte, lote_sur])
    sesion.flush()

    hoy = date.today()
    # 2 hembras adultas activas
    hembra_1 = Animal(
        rancho_id=rancho_id,
        corral_id=lote_norte.corral_id,
        folio='H-01',
        arete='1101',
        siniiga='484000001101',
        sexo='hembra',
        etapa='Adulta',
        estado_reproductivo='Lactancia',
        fecha_nacimiento=hoy - timedelta(days=600),
        estado='activo',
    )
    hembra_2 = Animal(
        rancho_id=rancho_id,
        corral_id=lote_sur.corral_id,
        folio='H-02',
        arete='1102',
        siniiga='484000001102',
        sexo='hembra',
        etapa='Adulta',
        estado_reproductivo='Gestante',
        fecha_nacimiento=hoy - timedelta(days=500),
        estado='activo',
    )
    # 1 semental activo
    semental_1 = Animal(
        rancho_id=rancho_id,
        corral_id=lote_norte.corral_id,
        folio='S-01',
        arete='2201',
        siniiga='484000002201',
        sexo='macho',
        etapa='Adulto',
        estado_reproductivo='Semental activo',
        fecha_nacimiento=hoy - timedelta(days=800),
        estado='activo',
    )
    # 2 crias activas (una marcada por etapa 'Cria' y otra recien nacida < 75 dias)
    cria_1 = Animal(
        rancho_id=rancho_id,
        corral_id=lote_norte.corral_id,
        folio='C-01',
        arete='3301',
        siniiga='484000003301',
        sexo='hembra',
        etapa='Cria',
        fecha_nacimiento=hoy - timedelta(days=25),
        estado='activo',
    )
    cria_2 = Animal(
        rancho_id=rancho_id,
        corral_id=lote_sur.corral_id,
        folio='C-02',
        arete='3302',
        siniiga='484000003302',
        sexo='macho',
        fecha_nacimiento=hoy - timedelta(days=15),
        estado='activo',
    )
    # 2 animales dados de baja (vendido y muerto) -> NO deben aparecer en inventario
    baja_vendido = Animal(
        rancho_id=rancho_id,
        folio='BAJA-01',
        arete='9901',
        siniiga='484000009901',
        sexo='hembra',
        etapa='Adulta',
        estado='vendido',
    )
    baja_muerto = Animal(
        rancho_id=rancho_id,
        folio='BAJA-02',
        arete='9902',
        siniiga='484000009902',
        sexo='macho',
        etapa='Adulto',
        estado='muerto',
    )
    sesion.add_all([hembra_1, hembra_2, semental_1, cria_1, cria_2, baja_vendido, baja_muerto])
    sesion.commit()

    cliente.post('/auth/login', data={'correo': 'samuel@corralito.mx', 'contrasena': 'Password123!'})

    # 1. API de inventario verifica contadores exactos (2 hembras, 1 semental, 2 crias = 5 activos)
    res_api = cliente.get('/api/inventario?categoria=hembras')
    assert res_api.status_code == 200
    datos = res_api.json()
    assert datos['contadores'] == {
        'hembras': 2,
        'sementales': 1,
        'crias': 2,
        'total_activos': 5,
    }
    assert [i['folio'] for i in datos['items']] == ['H-01', 'H-02']

    # 2. Pestana Sementales muestra solo S-01 y al tocarlo abre su ficha (CORE-06)
    html_sem = cliente.get('/animales?categoria=sementales')
    assert html_sem.status_code == 200
    assert 'S-01' in html_sem.text
    assert '2201' in html_sem.text
    assert 'H-01' not in html_sem.text
    assert 'BAJA-01' not in html_sem.text
    assert 'BAJA-02' not in html_sem.text
    assert f'/animales/{semental_1.animal_id}' in html_sem.text

    ficha_sem = cliente.get(f'/animales/{semental_1.animal_id}')
    assert ficha_sem.status_code == 200
    assert '484000002201' in ficha_sem.text

    # 3. Pestana Crias muestra C-01 y C-02
    html_crias = cliente.get('/animales?categoria=crias')
    assert html_crias.status_code == 200
    assert 'C-01' in html_crias.text
    assert 'C-02' in html_crias.text
    assert 'H-01' not in html_crias.text

    # 4. Busqueda por arete o SINIIGA y filtro por lote o estado
    por_siniiga = cliente.get('/api/inventario?categoria=hembras&q=484000001102')
    assert por_siniiga.status_code == 200
    assert [i['folio'] for i in por_siniiga.json()['items']] == ['H-02']

    por_lote = cliente.get(f'/api/inventario?categoria=hembras&lote={lote_norte.corral_id}')
    assert por_lote.status_code == 200
    assert [i['folio'] for i in por_lote.json()['items']] == ['H-01']

    por_estado = cliente.get('/api/inventario?categoria=hembras&estado_rep=Gestante')
    assert por_estado.status_code == 200
    assert [i['folio'] for i in por_estado.json()['items']] == ['H-02']


def test_carga_rapida_con_500_animales_y_paginacion(cliente_y_db):
    cliente, sesion = cliente_y_db
    prod = registrar_usuario(
        sesion,
        nombre='Productor Masivo',
        correo='masivo@corralito.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho 500 Ovinos',
    )
    rancho_id = prod.rancho_id
    hoy = date.today()

    # Insertar 500 animales activos en bloque: 300 hembras, 50 sementales y 150 crias
    lote_animales = []
    for i in range(300):
        lote_animales.append(Animal(
            rancho_id=rancho_id,
            folio=f'H-{i:04d}',
            arete=f'1{i:04d}',
            sexo='hembra',
            etapa='Adulta',
            fecha_nacimiento=hoy - timedelta(days=450),
            estado='activo',
        ))
    for i in range(50):
        lote_animales.append(Animal(
            rancho_id=rancho_id,
            folio=f'M-{i:04d}',
            arete=f'2{i:04d}',
            sexo='macho',
            etapa='Adulto',
            fecha_nacimiento=hoy - timedelta(days=500),
            estado='activo',
        ))
    for i in range(150):
        lote_animales.append(Animal(
            rancho_id=rancho_id,
            folio=f'C-{i:04d}',
            arete=f'3{i:04d}',
            sexo='hembra' if i % 2 == 0 else 'macho',
            etapa='Cria',
            fecha_nacimiento=hoy - timedelta(days=20),
            estado='activo',
        ))
    sesion.bulk_save_objects(lote_animales)
    sesion.commit()

    cliente.post('/api/auth/login', json={'correo': 'masivo@corralito.mx', 'contrasena': 'Password123!'})

    t0 = time.perf_counter()
    resp_p1 = cliente.get('/api/inventario?categoria=hembras&pagina=1&por_pagina=50')
    duracion_api = time.perf_counter() - t0

    assert resp_p1.status_code == 200
    assert duracion_api < 1.5
    data_p1 = resp_p1.json()
    assert data_p1['contadores'] == {
        'hembras': 300,
        'sementales': 50,
        'crias': 150,
        'total_activos': 500,
    }
    assert len(data_p1['items']) == 50
    assert data_p1['total'] == 300
    assert data_p1['total_paginas'] == 6
    assert data_p1['items'][0]['folio'] == 'H-0000'

    # Pagina 2 trae los siguientes 50 sin repetir
    resp_p2 = cliente.get('/api/inventario?categoria=hembras&pagina=2&por_pagina=50')
    assert resp_p2.status_code == 200
    data_p2 = resp_p2.json()
    assert len(data_p2['items']) == 50
    assert data_p2['items'][0]['folio'] == 'H-0050'

    # Pantalla HTML tambien carga rapido con paginacion
    t1 = time.perf_counter()
    html_p1 = cliente.get('/animales?categoria=hembras&pagina=1&por_pagina=50')
    duracion_html = time.perf_counter() - t1
    assert html_p1.status_code == 200
    assert duracion_html < 1.5
    assert 'Pagina 1 de 6' in html_p1.text
    assert 'H-0000' in html_p1.text
    assert 'H-0050' not in html_p1.text
