"""Pruebas del inventario y promedios agregados por rancho (IND-02).

Valores esperados del Excel del Mtro. Melendez:
- Hoja Ciclo: peso destete 17 kg, peso final 45 kg, GDP engorda 0.250 -> 112 dias.
- Hoja Ciclo: GDP predestete = (17 - 3.2) / 60 dias = 0.23 kg/dia.
- Hoja Registro (ciclo 1): (44.2 - 16.5) / 115 dias = 0.2409 kg/dia.
- Hoja Parametros: 25 hembras por semental (RelHM).
"""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.services import inventario as inv

RANCHO = 'rancho-1'
OTRO_RANCHO = 'rancho-2'
HOY = date(2026, 12, 1)


def _animal(**datos):
    """Arma un animal activo del RANCHO con los datos que se pasen."""
    base = {'rancho_id': RANCHO, 'estado': 'activo', 'sexo': 'hembra', 'raza': 'Dorper'}
    base.update(datos)
    return base


def test_dias_de_engorda_del_excel():
    assert inv.dias_de_engorda(45, 17, 0.25) == pytest.approx(112)


def test_gdp_engorda_registro_del_excel():
    assert inv.ganancia_diaria(16.5, 44.2, 115) == pytest.approx(0.2409, abs=1e-4)


def test_gdp_predestete_del_excel():
    nacimiento = date(2027, 1, 1)
    gdp = inv.ganancia_diaria_entre_fechas(3.2, nacimiento, 17, nacimiento + timedelta(days=60))
    assert gdp == pytest.approx(0.23)


def test_gdp_sin_fecha_regresa_none():
    assert inv.ganancia_diaria_entre_fechas(3.2, None, 17, date(2027, 3, 1)) is None


def test_gdp_con_dias_cero_marca_error():
    with pytest.raises(ValueError):
        inv.ganancia_diaria(3.2, 17, 0)


def test_peso_negativo_marca_error():
    with pytest.raises(ValueError):
        inv.ganancia_diaria(-1, 17, 60)


def test_promedio_ignora_none_y_lista_vacia():
    assert inv.promedio([10, None, 20]) == 15
    assert inv.promedio([]) is None


def test_edad_en_meses():
    assert inv.edad_en_meses(date(2026, 2, 15), HOY) == 9
    assert inv.rango_edad(date(2026, 2, 15), HOY) == '3 a 12 meses'
    assert inv.rango_edad(None, HOY) == 'sin dato'


def test_inventario_solo_cuenta_activos_del_rancho():
    animales = [
        _animal(sexo='hembra', etapa='adulta', fecha_nacimiento=date(2024, 1, 1)),
        _animal(sexo='macho', etapa='cordero', fecha_nacimiento=date(2026, 11, 1)),
        _animal(estado='muerto'),
        _animal(estado='vendido'),
        _animal(rancho_id=OTRO_RANCHO),
    ]
    r = inv.inventario(animales, RANCHO, HOY)
    assert r['total'] == 2
    assert r['por_sexo'] == {'hembra': 1, 'macho': 1}
    assert r['por_raza'] == {'Dorper': 2}
    assert r['por_edad'] == {'12 meses o mas': 1, 'menos de 3 meses': 1}
    assert r['por_estado_reproductivo'] == {'sin dato': 2}


def test_promedios_con_animales_de_la_sabana():
    # Folios 482 y 70 de la Sabana (pesos nacimiento / 120d / 150d)
    animales = [
        _animal(peso_nacimiento=3.8, peso_120d=43, peso_150d=53),
        _animal(peso_nacimiento=3.8, peso_120d=47, peso_150d=56),
        _animal(rancho_id=OTRO_RANCHO, peso_nacimiento=99),
    ]
    p = inv.promedios(animales, RANCHO)
    assert p['peso_nacimiento_promedio'] == pytest.approx(3.8)
    assert p['peso_120d_promedio'] == pytest.approx(45)
    assert p['peso_150d_promedio'] == pytest.approx(54.5)
    assert p['peso_destete_promedio'] is None
    assert p['gdp_engorda_promedio'] is None
    assert p['dias_engorda_promedio'] is None


def test_promedios_gdp_y_dias_de_engorda():
    destete = date(2027, 3, 1)
    animales = [_animal(
        fecha_nacimiento=destete - timedelta(days=60), peso_nacimiento=3.2,
        fecha_destete=destete, peso_destete=17,
        fecha_peso_final=destete + timedelta(days=112), peso_final=45)]
    p = inv.promedios(animales, RANCHO)
    assert p['gdp_predestete_promedio'] == pytest.approx(0.23)
    assert p['gdp_engorda_promedio'] == pytest.approx(0.25)
    assert p['dias_engorda_promedio'] == pytest.approx(112)


def test_resumen_rancho_sin_animales():
    r = inv.resumen_rancho([], RANCHO, HOY)
    assert r['inventario']['total'] == 0
    assert r['promedios']['peso_nacimiento_promedio'] is None


def test_relacion_hembras_por_semental_del_excel():
    assert inv.relacion_hembras_por_semental(100, 4) == pytest.approx(25)
    assert inv.relacion_hembras_por_semental(10, 0) is None


def test_inventario_cuenta_hembras_y_sementales():
    animales = [
        _animal(estado_reproductivo='gestante'),
        _animal(estado_reproductivo='lactancia'),
        _animal(estado_reproductivo='vacia'),
        _animal(estado_reproductivo='vacia', estado='desecho'),
        _animal(sexo='macho', estado_reproductivo='semental'),
        _animal(sexo='macho', etapa='cordero en engorda'),
    ]
    r = inv.inventario(animales, RANCHO, HOY)
    assert r['hembras_reproductoras'] == 3
    assert r['sementales'] == 1
    assert r['hembras_por_semental'] == pytest.approx(3)
    assert r['por_categoria'] == {'sin dato': 4, 'cordero en engorda': 1}


def test_asociacion_ve_cada_rancho_por_separado():
    animales = [
        _animal(peso_nacimiento=3.0),
        _animal(peso_nacimiento=4.0),
        _animal(rancho_id=OTRO_RANCHO, peso_nacimiento=5.0),
    ]
    r = inv.resumen_por_rancho(animales, [RANCHO, OTRO_RANCHO], HOY)
    assert r[RANCHO]['inventario']['total'] == 2
    assert r[RANCHO]['promedios']['peso_nacimiento_promedio'] == pytest.approx(3.5)
    assert r[OTRO_RANCHO]['inventario']['total'] == 1
    assert r[OTRO_RANCHO]['promedios']['peso_nacimiento_promedio'] == pytest.approx(5.0)


def test_registro_mal_capturado_no_tumba_el_reporte():
    destete = date(2027, 3, 1)
    animales = [
        _animal(fecha_destete=destete, peso_destete=17,
                fecha_peso_final=destete, peso_final=45),  # misma fecha: dias = 0
        _animal(fecha_destete=destete, peso_destete=17,
                fecha_peso_final=destete + timedelta(days=112), peso_final=45),
    ]
    p = inv.promedios(animales, RANCHO)
    assert p['gdp_engorda_promedio'] == pytest.approx(0.25)
    assert p['dias_engorda_promedio'] == pytest.approx(112)


def test_registros_desde_modelos_animal_y_pesajes():
    nac = date(2027, 1, 1)
    animal = SimpleNamespace(
        animal_id=1, rancho_id=RANCHO, estado='activo', sexo='macho',
        raza=SimpleNamespace(nombre='Dorper'), etapa='cordero en engorda',
        estado_reproductivo=None, fecha_nacimiento=nac)
    pesajes = [
        SimpleNamespace(animal_id=1, fecha=nac + timedelta(days=60), peso_kg=17, tipo='destete'),
        SimpleNamespace(animal_id=1, fecha=nac, peso_kg=3.2, tipo='nacimiento'),
        SimpleNamespace(animal_id=1, fecha=nac + timedelta(days=100), peso_kg=30, tipo='rutina'),
        SimpleNamespace(animal_id=1, fecha=nac + timedelta(days=172), peso_kg=45, tipo='rutina'),
        SimpleNamespace(animal_id=2, fecha=nac, peso_kg=99, tipo='nacimiento'),
    ]
    [r] = inv.registros_desde_modelos([animal], pesajes)
    assert r['raza'] == 'Dorper'
    assert r['peso_nacimiento'] == 3.2
    assert r['peso_destete'] == 17
    assert r['peso_final'] == 45
    p = inv.promedios([r], RANCHO)
    assert p['gdp_predestete_promedio'] == pytest.approx(0.23)
    assert p['dias_engorda_promedio'] == pytest.approx(112)
