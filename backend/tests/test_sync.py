"""Pruebas de POST /api/sync (AWS-06): idempotencia, permisos y resultados por operacion."""
import uuid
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
from app.models.operacion_sync import OperacionSync
from app.models.pesaje import Pesaje
from app.schemas.sync import MAX_OPERACIONES_POR_LOTE
from app.services.auth_service import registrar_usuario
from app.services.bajas_service import asegurar_catalogo_motivos

HOY = date.today()


@pytest.fixture()
def cliente_y_db():
    """TestClient con BD SQLite en memoria aislada por prueba."""
    engine = create_engine(
        'sqlite://',
        connect_args={'check_same_thread': False},
        poolclass=StaticPool,
        execution_options={'schema_translate_map': {ESQUEMA: None}},
    )
    Base.metadata.create_all(engine)
    sesion = sessionmaker(bind=engine, autoflush=False, autocommit=False)()

    def override_get_db():
        yield sesion

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as cliente:
        yield cliente, sesion
    app.dependency_overrides.clear()
    sesion.close()


def _entrar(cliente, correo):
    cliente.post('/api/auth/login', json={'correo': correo, 'contrasena': 'Password123!'})


def _productor(cliente, sesion, correo='samuel@corralito.mx', rancho='Rancho La Esperanza'):
    usuario = registrar_usuario(
        sesion, nombre='Samuel', correo=correo, contrasena='Password123!',
        rol='productor', nombre_rancho=rancho)
    _entrar(cliente, correo)
    return usuario


def _animal(sesion, rancho_id, folio):
    animal = Animal(
        rancho_id=rancho_id, folio=folio, sexo='hembra',
        fecha_nacimiento=HOY - timedelta(days=400), motivo_ingreso='nacimiento')
    sesion.add(animal)
    sesion.commit()
    return animal


def _pesaje(animal, kg=31.5, fecha=None, op_id=None):
    return {
        'id': str(op_id or uuid.uuid4()), 'tipo': 'pesaje.registrar',
        'capturada_en': '2026-12-03T10:15:00-06:00',
        'datos': {'animal_id': str(animal.animal_id), 'fecha': (fecha or HOY).isoformat(), 'peso_kg': kg},
    }


def _baja(animal, motivo_id, op_id=None):
    return {
        'id': str(op_id or uuid.uuid4()), 'tipo': 'baja.registrar',
        'datos': {'animal_id': str(animal.animal_id), 'tipo': 'muerto', 'fecha': HOY.isoformat(),
                  'motivo_baja_id': str(motivo_id)},
    }


def _motivo(sesion):
    return asegurar_catalogo_motivos(sesion)[0].motivo_baja_id


def _enviar(cliente, operaciones):
    return cliente.post('/api/sync', json={'dispositivo': 'cel-1', 'operaciones': operaciones})


def test_aplica_pesajes_y_bajas_y_responde_cada_operacion(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a, b = _animal(sesion, dueno.rancho_id, '0142'), _animal(sesion, dueno.rancho_id, '0143')

    resp = _enviar(cliente, [_pesaje(a), _baja(b, _motivo(sesion))])

    assert resp.status_code == 200
    cuerpo = resp.json()
    assert [r['estado'] for r in cuerpo['resultados']] == ['aplicada', 'aplicada']
    assert cuerpo['resumen'] == {'aplicadas': 2, 'duplicadas': 0, 'rechazadas': 0, 'en_revision': 0}
    assert sesion.query(Pesaje).count() == 1
    sesion.expire_all()
    assert sesion.get(Animal, b.animal_id).estado == 'muerto'


def test_reenviar_el_mismo_lote_dos_veces_no_duplica(cliente_y_db):
    """Criterio: idempotente por id de operacion."""
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a, b = _animal(sesion, dueno.rancho_id, '0142'), _animal(sesion, dueno.rancho_id, '0143')
    lote = [_pesaje(a), _baja(b, _motivo(sesion))]

    primero = _enviar(cliente, lote).json()
    segundo = _enviar(cliente, lote).json()

    assert primero['resumen']['aplicadas'] == 2
    assert [r['estado'] for r in segundo['resultados']] == ['duplicada', 'duplicada']
    assert segundo['resumen'] == {'aplicadas': 0, 'duplicadas': 2, 'rechazadas': 0, 'en_revision': 0}
    assert sesion.query(Pesaje).count() == 1
    assert sesion.query(OperacionSync).count() == 2


def test_mismo_id_dos_veces_en_el_mismo_lote(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a = _animal(sesion, dueno.rancho_id, '0142')
    op = _pesaje(a)

    cuerpo = _enviar(cliente, [op, op]).json()

    assert [r['estado'] for r in cuerpo['resultados']] == ['aplicada', 'duplicada']
    assert sesion.query(Pesaje).count() == 1


def test_una_operacion_rechazada_no_frena_a_las_demas(cliente_y_db):
    """Criterio: responde que operaciones se aplicaron y cuales fallaron."""
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a, b = _animal(sesion, dueno.rancho_id, '0142'), _animal(sesion, dueno.rancho_id, '0143')
    motivo = _motivo(sesion)
    _enviar(cliente, [_baja(b, motivo)])  # b ya queda dado de baja

    cuerpo = _enviar(cliente, [_baja(b, motivo), _pesaje(a)]).json()

    assert [r['estado'] for r in cuerpo['resultados']] == ['rechazada', 'aplicada']
    assert 'ya fue dado de baja' in cuerpo['resultados'][0]['motivo']
    assert cuerpo['resumen']['rechazadas'] == 1 and cuerpo['resumen']['aplicadas'] == 1
    assert sesion.query(Pesaje).count() == 1


def test_reenviar_una_rechazada_responde_duplicada_con_su_motivo(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a = _animal(sesion, dueno.rancho_id, '0142')
    malo = _pesaje(a, kg=-3)

    primero = _enviar(cliente, [malo]).json()['resultados'][0]
    segundo = _enviar(cliente, [malo]).json()['resultados'][0]

    assert primero['estado'] == 'rechazada' and 'mayor a 0' in primero['motivo']
    assert segundo['estado'] == 'duplicada' and segundo['motivo'] == primero['motivo']
    assert sesion.query(Pesaje).count() == 0


@pytest.mark.parametrize('cambio,texto', [
    ({'tipo': 'nacimiento.inventado'}, 'no soportado'),
    ({'datos': {'animal_id': 'no-es-uuid', 'fecha': '2026-01-01', 'peso_kg': 30}}, 'identificador valido'),
    ({'datos': {'animal_id': str(uuid.uuid4()), 'fecha': '01/01/2026', 'peso_kg': 30}}, 'AAAA-MM-DD'),
    ({'datos': {'animal_id': str(uuid.uuid4()), 'fecha': '2026-01-01', 'peso_kg': 'mucho'}}, 'numero'),
])
def test_operaciones_invalidas_se_rechazan_con_motivo(cliente_y_db, cambio, texto):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    op = _pesaje(_animal(sesion, dueno.rancho_id, '0142'))
    op.update(cambio)

    resultado = _enviar(cliente, [op]).json()['resultados'][0]

    assert resultado['estado'] == 'rechazada' and texto in resultado['motivo']


def test_pesaje_con_fecha_futura_se_rechaza(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a = _animal(sesion, dueno.rancho_id, '0142')

    resultado = _enviar(cliente, [_pesaje(a, fecha=HOY + timedelta(days=3))]).json()['resultados'][0]

    assert resultado['estado'] == 'rechazada' and 'futura' in resultado['motivo']


def test_no_se_puede_escribir_en_el_rancho_de_otro(cliente_y_db):
    cliente, sesion = cliente_y_db
    ajeno = registrar_usuario(
        sesion, nombre='Otro', correo='otro@corralito.mx', contrasena='Password123!',
        rol='productor', nombre_rancho='Rancho Ajeno')
    animal_ajeno = _animal(sesion, ajeno.rancho_id, '0900')
    dueno = _productor(cliente, sesion)
    propio = _animal(sesion, dueno.rancho_id, '0142')

    de_otro_animal = _pesaje(animal_ajeno)
    con_rancho_ajeno = _pesaje(propio)
    con_rancho_ajeno['rancho_id'] = str(ajeno.rancho_id)

    cuerpo = _enviar(cliente, [de_otro_animal, con_rancho_ajeno]).json()

    assert [r['estado'] for r in cuerpo['resultados']] == ['rechazada', 'rechazada']
    assert 'No se encontro el animal' in cuerpo['resultados'][0]['motivo']
    assert 'rancho distinto' in cuerpo['resultados'][1]['motivo']
    assert sesion.query(Pesaje).count() == 0


def test_un_id_usado_por_otro_rancho_no_revela_nada(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a = _animal(sesion, dueno.rancho_id, '0142')
    op = _pesaje(a)
    assert _enviar(cliente, [op]).json()['resultados'][0]['estado'] == 'aplicada'

    cliente.cookies.clear()
    ajeno = registrar_usuario(
        sesion, nombre='Otro', correo='otro@corralito.mx', contrasena='Password123!',
        rol='productor', nombre_rancho='Rancho Ajeno')
    _entrar(cliente, 'otro@corralito.mx')
    resultado = _enviar(cliente, [op]).json()['resultados'][0]

    assert resultado['estado'] == 'rechazada' and 'en uso' in resultado['motivo']
    assert ajeno.rancho_id != dueno.rancho_id


def test_trabajador_sin_permiso_de_capturar_recibe_403(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a = _animal(sesion, dueno.rancho_id, '0142')
    trabajador = registrar_usuario(
        sesion, nombre='Pedro', correo='pedro@corralito.mx', contrasena='Password123!',
        rol='trabajador', rancho_id=dueno.rancho_id)
    trabajador.permiso_capturar = False
    sesion.commit()
    cliente.cookies.clear()
    _entrar(cliente, 'pedro@corralito.mx')

    resp = _enviar(cliente, [_pesaje(a)])

    assert resp.status_code == 403
    assert sesion.query(Pesaje).count() == 0


def test_sin_sesion_recibe_401(cliente_y_db):
    cliente, _ = cliente_y_db
    resp = _enviar(cliente, [])
    assert resp.status_code == 401


def test_lote_demasiado_grande_se_rechaza(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a = _animal(sesion, dueno.rancho_id, '0142')

    resp = _enviar(cliente, [_pesaje(a) for _ in range(MAX_OPERACIONES_POR_LOTE + 1)])

    assert resp.status_code == 422


def test_la_bitacora_guarda_quien_que_y_cuando_se_capturo(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = _productor(cliente, sesion)
    a = _animal(sesion, dueno.rancho_id, '0142')
    op = _pesaje(a)

    _enviar(cliente, [op])

    sesion.expire_all()
    fila = sesion.get(OperacionSync, uuid.UUID(op['id']))
    assert fila.usuario_id == dueno.usuario_id
    assert fila.rancho_id == dueno.rancho_id
    assert fila.tipo == 'pesaje.registrar' and fila.estado == 'aplicada'
    assert fila.capturada_en is not None
