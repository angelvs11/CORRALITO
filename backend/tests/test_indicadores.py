"""Pruebas de los indicadores reproductivos (IND-01).

Los valores esperados salen del Excel del Mtro. Melendez: 10 vientres expuestos,
prenez 88 %, partos 95 %, prolificidad 1.50 y 10 % de mortalidad predestete.
"""
import pytest

from app.services import indicadores as ind

# Escenario del Excel (hoja Ciclo, ciclo 1)
EXPUESTAS = 10
PRENADAS = 8.8          # 10 x 88 %
PARIDAS = 8.36          # 8.8 x 95 %
CRIAS_NACIDAS = 12.54   # 8.36 x 1.50
CRIAS_DESTETADAS = 11.286  # 12.54 x (1 - 10 %)


def test_prenez_del_excel():
    assert ind.porcentaje_prenez(PRENADAS, EXPUESTAS) == pytest.approx(0.88)


def test_partos_del_excel():
    assert ind.porcentaje_partos(PARIDAS, PRENADAS) == pytest.approx(0.95)


def test_prolificidad_del_excel():
    assert ind.prolificidad(CRIAS_NACIDAS, PARIDAS) == pytest.approx(1.50)


def test_mortalidad_del_excel():
    muertas = CRIAS_NACIDAS - CRIAS_DESTETADAS
    assert ind.porcentaje_mortalidad_predestete(muertas, CRIAS_NACIDAS) == pytest.approx(0.10)


def test_crias_al_destete_del_excel():
    assert ind.porcentaje_crias_al_destete(CRIAS_DESTETADAS, CRIAS_NACIDAS) == pytest.approx(0.90)


def test_resumen_completo_del_excel():
    r = ind.resumen_reproductivo(EXPUESTAS, PRENADAS, PARIDAS, CRIAS_NACIDAS, CRIAS_DESTETADAS)
    assert r['porcentaje_prenez'] == pytest.approx(0.88)
    assert r['porcentaje_partos'] == pytest.approx(0.95)
    assert r['prolificidad'] == pytest.approx(1.50)
    assert r['porcentaje_mortalidad_predestete'] == pytest.approx(0.10)
    assert r['porcentaje_crias_al_destete'] == pytest.approx(0.90)
    assert r['alerta_mortalidad'] is True  # 10 % pasa la meta de 3 %


def test_ejemplo_de_la_junta():
    """Septiembre: borrega 80 parió 2, borrega 24 parió 1 y borrega 30 parió 3."""
    assert ind.prolificidad(2 + 1 + 3, 3) == pytest.approx(2.0)


def test_rancho_sin_datos_regresa_none():
    assert ind.porcentaje_prenez(0, 0) is None
    assert ind.prolificidad(0, 0) is None
    assert ind.a_porcentaje(None) is None


def test_alerta_mortalidad():
    assert ind.mortalidad_en_alerta(0.02) is False
    assert ind.mortalidad_en_alerta(0.03) is False
    assert ind.mortalidad_en_alerta(0.031) is True
    assert ind.mortalidad_en_alerta(None) is False


def test_a_porcentaje():
    assert ind.a_porcentaje(0.88) == 88.0
    assert ind.a_porcentaje(0.12345, decimales=2) == 12.35


@pytest.mark.parametrize('funcion, args', [
    (ind.porcentaje_prenez, (11, 10)),      # mas prenadas que expuestas
    (ind.porcentaje_partos, (9, 8)),        # mas paridas que prenadas
    (ind.porcentaje_prenez, (-1, 10)),      # conteo negativo
    (ind.porcentaje_mortalidad_predestete, (5, 4)),
    (ind.porcentaje_crias_al_destete, (5, 4)),
])
def test_datos_imposibles_dan_error(funcion, args):
    with pytest.raises(ValueError):
        funcion(*args)
