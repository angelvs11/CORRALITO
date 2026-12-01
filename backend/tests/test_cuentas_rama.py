"""Pruebas de cuentas rama (trabajadores), permisos granulares y visibilidad inmediata (CORE-05)."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.main import app
from app.models.animal import Animal
from app.models.usuario import Usuario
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


def test_dueno_gestiona_equipo_alta_permisos_y_desactivacion(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = registrar_usuario(
        sesion,
        nombre='Samuel Dueno',
        correo='samuel@rancho.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho La Esperanza',
    )

    # Iniciar sesion como dueno
    login = cliente.post(
        '/auth/login',
        data={'correo': 'samuel@rancho.mx', 'contrasena': 'Password123!'},
        follow_redirects=False,
    )
    assert login.status_code == 303

    # Menu principal muestra enlace a "Mi equipo"
    inicio = cliente.get('/')
    assert inicio.status_code == 200
    assert '/equipo/mi-equipo' in inicio.text
    assert 'Mi equipo' in inicio.text

    # Pantalla "Mi equipo" carga correctamente
    vista = cliente.get('/equipo/mi-equipo')
    assert vista.status_code == 200
    assert 'Mi equipo' in vista.text

    # Dar de alta un trabajador (cuenta rama) con ver y capturar, sin editar ni exportar
    alta = cliente.post(
        '/equipo/mi-equipo',
        data={
            'nombre': 'Juan Trabajador',
            'correo': 'juan@rancho.mx',
            'contrasena': 'Trabajador123!',
            'permiso_ver': '1',
            'permiso_capturar': '1',
        },
    )
    assert alta.status_code == 200
    assert 'Juan Trabajador' in alta.text

    trabajador = sesion.query(Usuario).filter(Usuario.correo == 'juan@rancho.mx').first()
    assert trabajador is not None
    assert trabajador.rol == 'trabajador'
    assert trabajador.rancho_id == dueno.rancho_id
    assert trabajador.permiso_ver is True
    assert trabajador.permiso_capturar is True
    assert trabajador.permiso_editar is False
    assert trabajador.permiso_exportar is False
    assert trabajador.activo is True

    # Actualizar permisos del trabajador desde "Mi equipo"
    upd = cliente.post(
        f'/equipo/mi-equipo/{trabajador.usuario_id}/permisos',
        data={
            'permiso_ver': '1',
            'permiso_capturar': '1',
            'permiso_editar': '1',
            'permiso_exportar': '1',
        },
    )
    assert upd.status_code == 200
    sesion.refresh(trabajador)
    assert trabajador.permiso_editar is True
    assert trabajador.permiso_exportar is True

    # Desactivar la cuenta rama
    desact = cliente.post(
        f'/equipo/mi-equipo/{trabajador.usuario_id}/estado',
        data={'activo': '0'},
    )
    assert desact.status_code == 200
    sesion.refresh(trabajador)
    assert trabajador.activo is False


def test_trabajador_sin_permiso_editar_recibe_403_en_servidor(cliente_y_db):
    cliente, sesion = cliente_y_db
    dueno = registrar_usuario(
        sesion,
        nombre='Productor Dueno',
        correo='dueno@rancho.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho El Mezquite',
    )

    # El dueno crea un trabajador solo con ver y capturar (sin editar ni exportar)
    cliente.post('/api/auth/login', json={'correo': 'dueno@rancho.mx', 'contrasena': 'Password123!'})
    creado = cliente.post(
        '/api/equipo',
        json={
            'nombre': 'Pedro Corralero',
            'correo': 'pedro@rancho.mx',
            'contrasena': 'Pedro123!',
            'permiso_ver': True,
            'permiso_capturar': True,
            'permiso_editar': False,
            'permiso_exportar': False,
        },
    )
    assert creado.status_code == 201
    trabajador_id = creado.json()['usuario_id']

    # Creamos un animal inicial en el rancho
    animal = Animal(rancho_id=dueno.rancho_id, folio='0010', sexo='hembra', arete='5010')
    sesion.add(animal)
    sesion.commit()

    # El trabajador inicia sesion
    cliente.post('/api/auth/logout')
    login_trab = cliente.post(
        '/api/auth/login',
        json={'correo': 'pedro@rancho.mx', 'contrasena': 'Pedro123!'},
    )
    assert login_trab.status_code == 200

    # El trabajador NO puede entrar a "Mi equipo" (solo el dueno) -> 403
    assert cliente.get('/equipo/mi-equipo').status_code == 403

    # El trabajador sin permiso de editar intenta editar el animal -> 403 Forbidden
    intento_editar = cliente.put(
        f'/api/equipo/capturas/{animal.animal_id}',
        json={'folio': '0010-MOD', 'sexo': 'hembra', 'arete': '5010'},
    )
    assert intento_editar.status_code == 403

    # Tampoco puede exportar sin permiso -> 403 Forbidden
    assert cliente.get('/api/equipo/exportar').status_code == 403

    # El dueno le habilita permiso de editar y exportar
    cliente.post('/api/auth/logout')
    cliente.post('/api/auth/login', json={'correo': 'dueno@rancho.mx', 'contrasena': 'Password123!'})
    perm = cliente.patch(
        f'/api/equipo/{trabajador_id}/permisos',
        json={
            'permiso_ver': True,
            'permiso_capturar': True,
            'permiso_editar': True,
            'permiso_exportar': True,
        },
    )
    assert perm.status_code == 200

    # Ahora el trabajador vuelve a intentar editar y exportar -> 200 OK
    cliente.post('/api/auth/logout')
    cliente.post('/api/auth/login', json={'correo': 'pedro@rancho.mx', 'contrasena': 'Pedro123!'})
    edicion_ok = cliente.put(
        f'/api/equipo/capturas/{animal.animal_id}',
        json={'folio': '0010-MOD', 'sexo': 'hembra', 'arete': '5010'},
    )
    assert edicion_ok.status_code == 200
    assert edicion_ok.json()['folio'] == '0010-MOD'
    assert cliente.get('/api/equipo/exportar').status_code == 200


def test_lo_que_captura_el_trabajador_aparece_de_inmediato_para_el_dueno(cliente_y_db):
    cliente, sesion = cliente_y_db
    registrar_usuario(
        sesion,
        nombre='Samuel Gonzalez',
        correo='samuel@corralito.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho La Esperanza',
    )

    # 1. El dueno crea una cuenta rama con permiso de capturar
    cliente.post('/api/auth/login', json={'correo': 'samuel@corralito.mx', 'contrasena': 'Password123!'})
    cliente.post(
        '/api/equipo',
        json={
            'nombre': 'Carlos Capturista',
            'correo': 'carlos@corralito.mx',
            'contrasena': 'Carlos123!',
            'permiso_ver': True,
            'permiso_capturar': True,
            'permiso_editar': False,
            'permiso_exportar': False,
        },
    )
    cliente.post('/api/auth/logout')

    # 2. El trabajador inicia sesion y captura un animal nuevo en el corral
    cliente.post('/auth/login', data={'correo': 'carlos@corralito.mx', 'contrasena': 'Carlos123!'})
    captura = cliente.post(
        '/equipo/capturas',
        data={'folio': 'RAMA-777', 'sexo': 'hembra', 'arete': '9777'},
        follow_redirects=False,
    )
    assert captura.status_code == 303
    cliente.post('/auth/logout')

    # 3. El dueno inicia sesion y ve de inmediato el registro capturado por su trabajador
    cliente.post('/auth/login', data={'correo': 'samuel@corralito.mx', 'contrasena': 'Password123!'})
    inicio_dueno = cliente.get('/')
    assert inicio_dueno.status_code == 200
    assert 'RAMA-777' in inicio_dueno.text
    assert '9777' in inicio_dueno.text

    resumen_dueno = cliente.get('/api/ranchos/activo/resumen')
    assert resumen_dueno.status_code == 200
    folios = [a['folio'] for a in resumen_dueno.json()['animales']]
    assert 'RAMA-777' in folios


def test_trabajador_desactivado_no_puede_iniciar_sesion_ni_operar(cliente_y_db):
    cliente, sesion = cliente_y_db
    registrar_usuario(
        sesion,
        nombre='Dueno Rancho',
        correo='dueno2@rancho.mx',
        contrasena='Password123!',
        rol='productor',
        nombre_rancho='Rancho Norte',
    )

    cliente.post('/api/auth/login', json={'correo': 'dueno2@rancho.mx', 'contrasena': 'Password123!'})
    creado = cliente.post(
        '/api/equipo',
        json={
            'nombre': 'Luis Temporal',
            'correo': 'luis@rancho.mx',
            'contrasena': 'Luis123!',
            'permiso_ver': True,
            'permiso_capturar': True,
        },
    )
    trabajador_id = creado.json()['usuario_id']

    # El dueno desactiva la cuenta rama
    desact = cliente.post(f'/api/equipo/{trabajador_id}/desactivar')
    assert desact.status_code == 200
    assert desact.json()['activo'] is False
    cliente.post('/api/auth/logout')

    # El trabajador desactivado ya no puede iniciar sesion
    login_fallido = cliente.post(
        '/api/auth/login',
        json={'correo': 'luis@rancho.mx', 'contrasena': 'Luis123!'},
    )
    assert login_fallido.status_code == 401
