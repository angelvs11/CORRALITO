"""Pruebas del panel de reportes de inicio para Productor y Asociacion (IND-06).

Revisa que:
- Es la primera pantalla despues del login y se lee en celular (viewport).
- Muestra cada tarjeta y cada tarjeta lleva a su detalle.
- El productor solo ve su rancho; asociacion/tecnico ven un resumen por rancho afiliado,
  cada uno por separado (nunca sumados) y nunca ranchos de otra asociacion.
- Un rancho sin animales sale todo en "Sin datos" y los modulos que aun no existen
  (DES-01, NAC-01) salen en "Proximamente" sin romper la pantalla.
"""
import re
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.db import ESQUEMA, Base, get_db
from app.core.security import hashear_contrasena
from app.main import app
from app.models.animal import Animal
from app.models.asociacion import Asociacion
from app.models.nacimiento import Nacimiento
from app.models.pesaje import Pesaje
from app.models.rancho import Rancho
from app.models.usuario import Usuario
from app.services import costos, panel

CLAVE = 'Clave123!'
HOY = date.today()
TARJETAS = ('inventario', 'partos', 'destete', 'mortalidad', 'indicadores', 'desecho', 'costos')
ENLACES = {
    'inventario': '/animales',
    'mortalidad': '/bajas',
    'indicadores': '/indicadores',
    'desecho': '/desecho',
    'costos': '/costos',
}


# --- Datos de prueba ---


def _animal(sesion, rancho, folio, dias, sexo='hembra', **extra):
    """Guarda un animal con la edad (dias) indicada."""
    animal = Animal(rancho_id=rancho.rancho_id, folio=folio, sexo=sexo,
                    fecha_nacimiento=HOY - timedelta(days=dias), **extra)
    sesion.add(animal)
    sesion.flush()
    return animal


def _parto(sesion, madre, hace_dias, nacidas, vivas):
    """Guarda un parto de la madre hace N dias."""
    parto = Nacimiento(rancho_id=madre.rancho_id, madre_id=madre.animal_id,
                       fecha_parto=HOY - timedelta(days=hace_dias),
                       crias_nacidas=nacidas, crias_vivas=vivas)
    sesion.add(parto)
    sesion.flush()
    return parto


def _sembrar(sesion, rancho, prefijo, hembras_adultas):
    """Rancho con N hembras adultas, 1 semental, 1 parto este mes y 1 cria muerta."""
    madres = [_animal(sesion, rancho, f'{prefijo}-H{i}', 900, etapa='adulta',
                      estado_reproductivo='lactancia') for i in range(hembras_adultas)]
    _animal(sesion, rancho, f'{prefijo}-S1', 900, sexo='macho', etapa='semental')
    parto = _parto(sesion, madres[0], hace_dias=0, nacidas=2, vivas=1)
    cria = _animal(sesion, rancho, f'{prefijo}-C1', 0, etapa='cria',
                   madre_id=madres[0].animal_id, nacimiento_id=parto.nacimiento_id)
    sesion.add(Pesaje(rancho_id=rancho.rancho_id, animal_id=cria.animal_id, fecha=HOY,
                      peso_kg=4.2, tipo='nacimiento'))
    _animal(sesion, rancho, f'{prefijo}-X1', 900, estado='desecho')  # dado de baja
    return madres


def _usuario(sesion, correo, rol, rancho=None, asociacion=None):
    usuario = Usuario(nombre=f'Usuario {rol}', correo=correo, rol=rol,
                      contrasena_hash=hashear_contrasena(CLAVE),
                      rancho_id=rancho.rancho_id if rancho else None,
                      asociacion_id=asociacion.asociacion_id if asociacion else None)
    sesion.add(usuario)
    return usuario


@pytest.fixture()
def entorno():
    """BD SQLite en memoria: 2 asociaciones, 3 ranchos con datos y 1 rancho vacio."""
    engine = create_engine(
        'sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool,
        execution_options={'schema_translate_map': {ESQUEMA: None}})
    Base.metadata.create_all(engine)
    sesion = sessionmaker(bind=engine, autoflush=False, autocommit=False)()

    jalisco = Asociacion(nombre='Ovinocultores Jalisco')
    michoacan = Asociacion(nombre='Ovinocultores Michoacan')
    sesion.add_all([jalisco, michoacan])
    sesion.flush()
    alfa = Rancho(nombre='Rancho Alfa', municipio='Zapopan', asociacion_id=jalisco.asociacion_id)
    beta = Rancho(nombre='Rancho Beta', municipio='Tepatitlan', asociacion_id=jalisco.asociacion_id)
    externo = Rancho(nombre='Rancho Externo', municipio='Morelia', asociacion_id=michoacan.asociacion_id)
    vacio = Rancho(nombre='Rancho Vacio', municipio='Tala')
    sesion.add_all([alfa, beta, externo, vacio])
    sesion.flush()

    _sembrar(sesion, alfa, 'ALFA', hembras_adultas=3)
    _sembrar(sesion, beta, 'BETA', hembras_adultas=5)
    _sembrar(sesion, externo, 'EXT', hembras_adultas=7)

    _usuario(sesion, 'prod@alfa.mx', 'productor', rancho=alfa, asociacion=jalisco)
    _usuario(sesion, 'prod@vacio.mx', 'productor', rancho=vacio)
    _usuario(sesion, 'asoc@jalisco.mx', 'asociacion', asociacion=jalisco)
    _usuario(sesion, 'tecnico@jalisco.mx', 'tecnico', asociacion=jalisco)
    sesion.commit()

    def override_get_db():
        yield sesion

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as cliente:
        yield cliente, sesion, {'alfa': alfa, 'beta': beta, 'externo': externo, 'vacio': vacio}
    app.dependency_overrides.clear()
    sesion.close()


def _entrar(cliente, correo):
    """Inicia sesion por la pantalla de login y regresa la respuesta de la redireccion."""
    return cliente.post('/auth/login', data={'correo': correo, 'contrasena': CLAVE},
                        follow_redirects=False)


def _tarjeta(html, clave):
    """HTML de una tarjeta del panel por su data-tarjeta."""
    m = re.search(rf'<(a|div)[^>]*data-tarjeta="{clave}"[^>]*>(.*?)</\1>', html, re.S)
    assert m, f'no aparece la tarjeta {clave}'
    return m.group(0)


# --- Primera pantalla y celular ---


def test_login_redirige_al_panel_como_primera_pantalla(entorno):
    cliente, _, _ = entorno
    resp = _entrar(cliente, 'prod@alfa.mx')
    assert resp.status_code == 303
    assert resp.headers['location'] == '/'
    panel_html = cliente.get('/')
    assert panel_html.status_code == 200
    assert 'data-panel="rancho"' in panel_html.text


def test_sin_sesion_el_panel_manda_al_login(entorno):
    cliente, _, _ = entorno
    resp = cliente.get('/', follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers['location'] == '/auth/login'


def test_panel_incluye_viewport_para_celular(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@alfa.mx')
    html = cliente.get('/').text
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html


# --- Tarjetas y enlaces ---


def test_panel_responde_200_y_muestra_cada_tarjeta(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@alfa.mx')
    resp = cliente.get('/')
    assert resp.status_code == 200
    for clave in TARJETAS:
        assert f'data-tarjeta="{clave}"' in resp.text
    for titulo in ('Inventario', 'Partos del mes', 'Crias por destetar', 'Mortalidad',
                   'Indicadores reproductivos', 'Revisar para desecho', 'Costos y utilidad'):
        assert titulo in resp.text


def test_cada_tarjeta_lleva_a_su_detalle(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@alfa.mx')
    html = cliente.get('/').text
    for clave, ruta in ENLACES.items():
        tarjeta = _tarjeta(html, clave)
        assert tarjeta.startswith(f'<a href="{ruta}"'), clave
        assert cliente.get(ruta).status_code == 200, ruta


def test_tarjetas_con_datos_del_rancho(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@alfa.mx')
    html = cliente.get('/').text
    inventario = _tarjeta(html, 'inventario')
    assert '<strong>5</strong>' in inventario  # 3 hembras + semental + cria (sin la de baja)
    assert 'badge-hembra">Hembras: 4' in inventario  # color con texto
    assert 'badge-macho">Machos: 1' in inventario
    assert 'Semental: 1' in inventario
    assert '<strong>1</strong>' in _tarjeta(html, 'partos')
    assert '50.0 %' in _tarjeta(html, 'mortalidad')  # 1 de 2 crias murio al nacer
    assert 'Atencion' in _tarjeta(html, 'mortalidad')  # arriba de la meta de 3 %


def test_panel_absorbe_el_contador_de_desecho_sin_duplicarlo(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@alfa.mx')
    html = cliente.get('/').text
    assert html.count('data-contador="desecho"') == 1
    assert html.count('href="/desecho"') == 1


def test_detalle_de_indicadores(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@alfa.mx')
    resp = cliente.get('/indicadores')
    assert resp.status_code == 200
    assert 'Indicadores reproductivos' in resp.text
    assert 'Prolificidad' in resp.text
    assert '1 prenadas / 3 vientres' in resp.text


# --- Seguridad: cada quien ve solo lo suyo ---


def test_productor_solo_ve_su_rancho(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@alfa.mx')
    html = cliente.get('/').text
    assert 'Panel de Rancho Alfa' in html
    assert 'Rancho Beta' not in html and 'Rancho Externo' not in html
    assert 'BETA-' not in html and 'EXT-' not in html
    assert 'data-panel="asociacion"' not in html
    assert 'data-rancho=' not in html


def test_productor_no_puede_ver_otro_rancho_con_parametros(entorno):
    cliente, _, ranchos = entorno
    _entrar(cliente, 'prod@alfa.mx')
    html = cliente.get('/', params={'rancho_id': str(ranchos['beta'].rancho_id)}).text
    assert 'Panel de Rancho Alfa' in html and 'Rancho Beta' not in html
    cambio = cliente.post('/ranchos/seleccionar', follow_redirects=False,
                          data={'rancho_id': str(ranchos['beta'].rancho_id), 'siguiente': '/'})
    assert cambio.status_code == 403
    assert 'Panel de Rancho Alfa' in cliente.get('/').text


@pytest.mark.parametrize('correo', ['asoc@jalisco.mx', 'tecnico@jalisco.mx'])
def test_asociacion_y_tecnico_ven_resumen_separado_por_rancho(entorno, correo):
    cliente, _, ranchos = entorno
    _entrar(cliente, correo)
    html = cliente.get('/').text
    assert 'Resumen por rancho afiliado' in html
    assert html.count('data-rancho=') == 2
    for nombre in ('alfa', 'beta'):
        assert f'data-rancho="{ranchos[nombre].rancho_id}"' in html
    assert str(ranchos['externo'].rancho_id) not in html and 'Rancho Externo' not in html
    # Cada rancho con sus propias cifras (Alfa 5 activos, Beta 7), nunca sumados (12)
    assert 'Animales activos: 5' in html and 'Animales activos: 7' in html
    assert 'Animales activos: 12' not in html


def test_asociacion_abre_el_panel_de_otro_rancho_afiliado(entorno):
    cliente, _, ranchos = entorno
    _entrar(cliente, 'asoc@jalisco.mx')
    assert 'Panel de Rancho Alfa' in cliente.get('/').text
    cambio = cliente.post('/ranchos/seleccionar', follow_redirects=False,
                          data={'rancho_id': str(ranchos['beta'].rancho_id), 'siguiente': '/'})
    assert cambio.status_code == 303 and cambio.headers['location'] == '/'
    assert 'Panel de Rancho Beta' in cliente.get('/').text
    intruso = cliente.post('/ranchos/seleccionar', follow_redirects=False,
                           data={'rancho_id': str(ranchos['externo'].rancho_id), 'siguiente': '/'})
    assert intruso.status_code == 403


# --- Sin datos y modulos que aun no existen ---


def test_rancho_sin_animales_todo_en_sin_datos(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@vacio.mx')
    resp = cliente.get('/')
    assert resp.status_code == 200
    for clave in TARJETAS:
        tarjeta = _tarjeta(resp.text, clave)
        assert ('Sin datos' in tarjeta) or ('Proximamente' in tarjeta), clave
    for clave in ('inventario', 'partos', 'mortalidad', 'indicadores', 'desecho', 'costos'):
        assert '<strong>Sin datos</strong>' in _tarjeta(resp.text, clave), clave


def test_modulos_de_otros_aun_no_existen_salen_proximamente(entorno):
    cliente, _, _ = entorno
    _entrar(cliente, 'prod@alfa.mx')
    html = cliente.get('/').text
    destete = _tarjeta(html, 'destete')
    assert destete.startswith('<div') and '<strong>Proximamente</strong>' in destete
    partos = _tarjeta(html, 'partos')
    assert partos.startswith('<div') and 'proximamente (NAC-01)' in partos


def test_tarjetas_se_activan_cuando_existe_el_modulo(entorno):
    _, sesion, ranchos = entorno
    rutas = panel.rutas_de_la_app(app) | {'/destete', '/nacimientos/nuevo'}
    tarjetas = {t['clave']: t for t in panel.tarjetas_del_rancho(sesion, ranchos['alfa'], rutas)}
    assert tarjetas['destete']['href'] == '/destete' and tarjetas['destete']['estado'] == 'ok'
    assert tarjetas['partos']['href'] == '/nacimientos'


def test_si_un_servicio_falla_el_panel_no_se_rompe(entorno, monkeypatch):
    cliente, _, _ = entorno

    def falla(*args, **kwargs):
        raise RuntimeError('servicio caido')

    monkeypatch.setattr(costos, 'resumen_costos', falla)
    _entrar(cliente, 'prod@alfa.mx')
    resp = cliente.get('/')
    assert resp.status_code == 200
    assert '<strong>Sin datos</strong>' in _tarjeta(resp.text, 'costos')


def test_ruta_disponible():
    rutas = {'/', '/bajas', '/bajas/nueva'}
    assert panel.ruta_disponible(rutas, '/bajas')
    assert not panel.ruta_disponible(rutas, '/destete')
    assert not panel.ruta_disponible({'/bajasx'}, '/bajas')
