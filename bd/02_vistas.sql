-- =====================================================================
-- CORRALITO / OviApp (AgroTech) - Diseno de Bases de Datos
-- Entregable 4: 02_vistas.sql  (tarjeta Trello BD-02)
--
-- Vistas que alimentan las pantallas de la app. Se ejecuta completo,
-- de una sola vez, DESPUES de 01_ddl.sql (BD-01), en el esquema agrotech.
--
-- Reglas que respetan todas las vistas:
--   * Nombre v_<nombre>, columnas listadas con alias claros (sin SELECT *).
--   * Todas exponen rancho_id para que la app filtre: WHERE rancho_id = :rancho
--   * Divisiones protegidas contra cero con NULLIF.
--   * Los animales nunca se borran: se usa estado (activo, vendido, muerto, desecho).
--   * Destete = fecha de nacimiento + ranchos.dias_destete (75 por defecto).
--   * Indicadores con las formulas del Excel del Mtro. Melendez.
--
-- Nombres de tablas y columnas: modelo de CORE-01 (bd/modelo.dbml), que
-- 01_ddl.sql debe respetar. Valores de pesajes.tipo usados por el equipo
-- (services/inventario.py): 'nacimiento', 'destete', '120d', '150d'.
--
-- Vista                    Pantalla                                   Tipo
-- v_inventario_rancho      Mis animales / Inventario (+ tarjeta Inicio)
-- v_ficha_animal           Ficha del animal y Genealogia
-- v_pesajes_animal         Pesajes del animal (ficha)                 VENTANA (LAG)
-- v_alertas_destete        Destete (+ tarjeta Inicio)
-- v_indicadores_rancho     Indicadores reproductivos (+ tarjeta)      GROUP BY
-- v_sabana                 Exportar Sabana a Excel (24 columnas A-X)
-- =====================================================================

SET search_path TO agrotech, public;


-- ---------------------------------------------------------------------
-- 1) v_inventario_rancho
-- Pantalla: "Mis animales" (inventario, /animales), tarjeta Inventario del
-- menu de Inicio y selector de madre/padre en "Registrar parto".
-- Que hace: lista los animales ACTIVOS del rancho, los clasifica en
-- hembra reproductora, semental o cria/reemplazo, y calcula su edad
-- (dias y meses) a la fecha de hoy. La edad no se guarda: se calcula.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW agrotech.v_inventario_rancho AS
SELECT
    a.rancho_id                                         AS rancho_id,
    a.animal_id                                         AS animal_id,
    a.folio                                             AS folio,
    a.arete                                             AS arete,
    a.siniiga                                           AS siniiga,
    a.sexo                                              AS sexo,
    r.nombre                                            AS raza,
    c.nombre                                            AS corral,
    a.etapa                                             AS etapa,
    a.estado_reproductivo                               AS estado_reproductivo,
    CASE
        WHEN a.sexo = 'macho'
             AND lower(trim(a.estado_reproductivo)) = 'semental'
            THEN 'semental'
        WHEN a.sexo = 'hembra'
             AND lower(trim(a.estado_reproductivo)) IN ('vacia', 'gestante', 'lactancia')
            THEN 'hembra reproductora'
        ELSE 'cria o reemplazo'
    END                                                 AS categoria,
    a.fecha_nacimiento                                  AS fecha_nacimiento,
    (CURRENT_DATE - a.fecha_nacimiento)                 AS edad_dias,
    (EXTRACT(YEAR FROM age(CURRENT_DATE, a.fecha_nacimiento)) * 12
     + EXTRACT(MONTH FROM age(CURRENT_DATE, a.fecha_nacimiento)))::int
                                                        AS edad_meses
FROM agrotech.animales a
LEFT JOIN agrotech.razas    r ON r.raza_id   = a.raza_id
LEFT JOIN agrotech.corrales c ON c.corral_id = a.corral_id
WHERE a.estado = 'activo';

COMMENT ON VIEW agrotech.v_inventario_rancho IS
    'Pantalla Mis animales / Inventario: animales activos con categoria y edad calculada.';


-- ---------------------------------------------------------------------
-- 2) v_ficha_animal
-- Pantalla: "Ficha del animal" (hembra y macho, /animales/{id}) y
-- "Genealogia" (se recorre por madre_id / padre_id).
-- Que hace: un renglon por animal (activo o dado de baja) con sus datos
-- de identificacion, madre, padre (relacion recursiva), edad calculada y
-- su ultimo peso registrado.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW agrotech.v_ficha_animal AS
SELECT
    a.rancho_id                                         AS rancho_id,
    a.animal_id                                         AS animal_id,
    a.folio                                             AS folio,
    a.arete                                             AS arete,
    a.siniiga                                           AS siniiga,
    a.sexo                                              AS sexo,
    r.nombre                                            AS raza,
    a.color                                             AS color,
    a.fecha_nacimiento                                  AS fecha_nacimiento,
    (CURRENT_DATE - a.fecha_nacimiento)                 AS edad_dias,
    (EXTRACT(YEAR FROM age(CURRENT_DATE, a.fecha_nacimiento)) * 12
     + EXTRACT(MONTH FROM age(CURRENT_DATE, a.fecha_nacimiento)))::int
                                                        AS edad_meses,
    a.etapa                                             AS etapa,
    a.estado_reproductivo                               AS estado_reproductivo,
    a.estado                                            AS estado,
    a.fecha_baja                                        AS fecha_baja,
    mb.nombre                                           AS motivo_baja,
    a.criador                                           AS criador,
    a.propietario                                       AS propietario,
    a.motivo_ingreso                                    AS motivo_ingreso,
    a.foto_url                                          AS foto_url,
    a.madre_id                                          AS madre_id,
    m.folio                                             AS madre_folio,
    m.siniiga                                           AS madre_siniiga,
    a.padre_id                                          AS padre_id,
    p.folio                                             AS padre_folio,
    p.siniiga                                           AS padre_siniiga,
    up.fecha                                            AS ultimo_peso_fecha,
    up.peso_kg                                          AS ultimo_peso_kg
FROM agrotech.animales a
LEFT JOIN agrotech.razas       r  ON r.raza_id        = a.raza_id
LEFT JOIN agrotech.motivos_baja mb ON mb.motivo_baja_id = a.motivo_baja_id
LEFT JOIN agrotech.animales    m  ON m.animal_id      = a.madre_id
LEFT JOIN agrotech.animales    p  ON p.animal_id      = a.padre_id
LEFT JOIN LATERAL (
    SELECT pe.fecha, pe.peso_kg
    FROM agrotech.pesajes pe
    WHERE pe.animal_id = a.animal_id
    ORDER BY pe.fecha DESC, pe.creado_en DESC
    LIMIT 1
) up ON TRUE;

COMMENT ON VIEW agrotech.v_ficha_animal IS
    'Pantallas Ficha del animal y Genealogia: datos, madre, padre, edad y ultimo peso.';


-- ---------------------------------------------------------------------
-- 3) v_pesajes_animal   (FUNCION DE VENTANA: LAG ... OVER)
-- Pantalla: seccion "Pesajes" de la Ficha del animal (historial de
-- mediciones y ganancia diaria de peso).
-- Que hace: por cada pesaje trae el pesaje anterior del MISMO animal con
-- LAG() OVER (PARTITION BY animal ORDER BY fecha) y calcula la ganancia
-- diaria = (peso final - peso inicial) / dias  (formula del Excel).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW agrotech.v_pesajes_animal AS
SELECT
    x.rancho_id                                         AS rancho_id,
    x.animal_id                                         AS animal_id,
    x.folio                                             AS folio,
    x.pesaje_id                                         AS pesaje_id,
    x.numero_pesaje                                     AS numero_pesaje,
    x.tipo                                              AS tipo,
    x.fecha                                             AS fecha,
    x.peso_kg                                           AS peso_kg,
    x.fecha_anterior                                    AS fecha_anterior,
    x.peso_anterior_kg                                  AS peso_anterior_kg,
    (x.fecha - x.fecha_anterior)                        AS dias_transcurridos,
    (x.peso_kg - x.peso_anterior_kg)                    AS ganancia_kg,
    ROUND((x.peso_kg - x.peso_anterior_kg)
          / NULLIF(x.fecha - x.fecha_anterior, 0), 3)   AS ganancia_diaria_kg
FROM (
    SELECT
        pe.rancho_id,
        pe.animal_id,
        a.folio,
        pe.pesaje_id,
        pe.tipo,
        pe.fecha,
        pe.peso_kg,
        ROW_NUMBER() OVER w                             AS numero_pesaje,
        LAG(pe.fecha)   OVER w                          AS fecha_anterior,
        LAG(pe.peso_kg) OVER w                          AS peso_anterior_kg
    FROM agrotech.pesajes pe
    JOIN agrotech.animales a ON a.animal_id = pe.animal_id
    WINDOW w AS (PARTITION BY pe.animal_id ORDER BY pe.fecha, pe.creado_en)
) x;

COMMENT ON VIEW agrotech.v_pesajes_animal IS
    'Seccion Pesajes de la Ficha: historial con ganancia diaria entre pesajes (LAG).';


-- ---------------------------------------------------------------------
-- 4) v_alertas_destete
-- Pantalla: "Destete" (/destete, DES-01) y tarjeta Destete del Inicio.
-- Que hace: crias activas que todavia no tienen destete registrado y cuya
-- fecha de destete (nacimiento + dias_destete del rancho, 75 por defecto)
-- cae dentro de los proximos 7 dias o ya paso (hasta 30 dias atras).
-- Una cria se considera destetada si su parto tiene fecha_destete o si
-- tiene un pesaje de tipo 'destete'.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW agrotech.v_alertas_destete AS
SELECT
    a.rancho_id                                         AS rancho_id,
    a.animal_id                                         AS animal_id,
    a.folio                                             AS folio,
    a.sexo                                              AS sexo,
    a.fecha_nacimiento                                  AS fecha_nacimiento,
    (CURRENT_DATE - a.fecha_nacimiento)                 AS edad_dias,
    ra.dias_destete                                     AS dias_destete,
    (a.fecha_nacimiento + ra.dias_destete)              AS fecha_destete_programada,
    ((a.fecha_nacimiento + ra.dias_destete) - CURRENT_DATE)
                                                        AS dias_para_destete,
    CASE
        WHEN (a.fecha_nacimiento + ra.dias_destete) <  CURRENT_DATE THEN 'atrasado'
        WHEN (a.fecha_nacimiento + ra.dias_destete) =  CURRENT_DATE THEN 'hoy'
        ELSE 'proximo'
    END                                                 AS estado_alerta,
    a.madre_id                                          AS madre_id,
    m.folio                                             AS madre_folio
FROM agrotech.animales a
JOIN agrotech.ranchos         ra ON ra.rancho_id    = a.rancho_id
LEFT JOIN agrotech.animales   m  ON m.animal_id     = a.madre_id
LEFT JOIN agrotech.nacimientos n ON n.nacimiento_id = a.nacimiento_id
WHERE a.estado = 'activo'
  AND a.fecha_nacimiento IS NOT NULL
  AND (a.madre_id IS NOT NULL OR a.nacimiento_id IS NOT NULL)
  AND n.fecha_destete IS NULL
  AND NOT EXISTS (
        SELECT 1
        FROM agrotech.pesajes pd
        WHERE pd.animal_id = a.animal_id
          AND pd.tipo = 'destete'
  )
  AND (a.fecha_nacimiento + ra.dias_destete)
        BETWEEN CURRENT_DATE - 30 AND CURRENT_DATE + 7;

COMMENT ON VIEW agrotech.v_alertas_destete IS
    'Pantalla Destete: crias que cumplen sus dias de destete (75 por defecto) sin destetar.';


-- ---------------------------------------------------------------------
-- 5) v_indicadores_rancho   (AGREGACION: GROUP BY)
-- Pantalla: "Indicadores reproductivos" (/indicadores) y tarjeta del Inicio.
-- Que hace: un renglon por rancho con los conteos del ultimo anio (365
-- dias) y los indicadores del Excel del Mtro. Melendez, igual que
-- services/panel.py:
--   expuestas   = hembras activas de 270 dias o mas (o sin fecha)
--   prenadas    =hembras que parieron en el periodo o hoy gestantes
--   % prenez    = prenadas / expuestas * 100
--   % partos    = paridas / prenadas * 100
--   prolificidad= crias nacidas / partos
--   % mortalidad= crias muertas (nacidas muertas + muertas antes del
--                 destete) / crias nacidas * 100
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW agrotech.v_indicadores_rancho AS
WITH
hembras AS (                      -- expuestas al empadre
    SELECT a.rancho_id,
           COUNT(*) AS expuestas
    FROM agrotech.animales a
    WHERE a.sexo = 'hembra'
      AND a.estado = 'activo'
      AND (a.fecha_nacimiento IS NULL
           OR a.fecha_nacimiento <= CURRENT_DATE - 270)
    GROUP BY a.rancho_id
),
partos AS (                       -- partos del ultimo anio
    SELECT n.rancho_id,
           COUNT(*)                                         AS partos,
           COUNT(DISTINCT n.madre_id)                       AS paridas,
           SUM(n.crias_nacidas)                             AS crias_nacidas,
           SUM(GREATEST(n.crias_nacidas - n.crias_vivas, 0)) AS nacidas_muertas
    FROM agrotech.nacimientos n
    WHERE n.fecha_parto BETWEEN CURRENT_DATE - 365 AND CURRENT_DATE
    GROUP BY n.rancho_id
),
prenadas AS (                     -- paridas en el periodo UNION gestantes hoy
    SELECT u.rancho_id,
           COUNT(DISTINCT u.animal_id) AS prenadas
    FROM (
        SELECT n.rancho_id, n.madre_id AS animal_id
        FROM agrotech.nacimientos n
        WHERE n.fecha_parto BETWEEN CURRENT_DATE - 365 AND CURRENT_DATE
        UNION
        SELECT a.rancho_id, a.animal_id
        FROM agrotech.animales a
        WHERE a.sexo = 'hembra'
          AND a.estado = 'activo'
          AND lower(trim(a.estado_reproductivo)) = 'gestante'
    ) u
    GROUP BY u.rancho_id
),
muertes AS (                      -- crias muertas antes del destete
    SELECT a.rancho_id,
           COUNT(*) AS muertas_predestete
    FROM agrotech.animales a
    JOIN agrotech.ranchos ra ON ra.rancho_id = a.rancho_id
    WHERE a.estado = 'muerto'
      AND a.madre_id IS NOT NULL
      AND a.fecha_nacimiento BETWEEN CURRENT_DATE - 365 AND CURRENT_DATE
      AND a.fecha_baja <= a.fecha_nacimiento + ra.dias_destete
    GROUP BY a.rancho_id
)
SELECT
    ra.rancho_id                                        AS rancho_id,
    ra.nombre                                           AS rancho,
    COALESCE(h.expuestas, 0)                            AS hembras_expuestas,
    COALESCE(pr.prenadas, 0)                            AS hembras_prenadas,
    COALESCE(p.paridas, 0)                              AS hembras_paridas,
    COALESCE(p.partos, 0)                               AS partos,
    COALESCE(p.crias_nacidas, 0)                        AS crias_nacidas,
    COALESCE(p.nacidas_muertas, 0)
      + COALESCE(m.muertas_predestete, 0)               AS crias_muertas,
    ROUND(100.0 * COALESCE(pr.prenadas, 0)
          / NULLIF(h.expuestas, 0), 1)                  AS porcentaje_prenez,
    ROUND(100.0 * COALESCE(p.paridas, 0)
          / NULLIF(pr.prenadas, 0), 1)                  AS porcentaje_partos,
    ROUND(1.0 * p.crias_nacidas
          / NULLIF(p.partos, 0), 2)                     AS prolificidad,
    ROUND(100.0 * (COALESCE(p.nacidas_muertas, 0) + COALESCE(m.muertas_predestete, 0))
          / NULLIF(p.crias_nacidas, 0), 1)              AS porcentaje_mortalidad
FROM agrotech.ranchos ra
LEFT JOIN hembras  h  ON h.rancho_id  = ra.rancho_id
LEFT JOIN partos   p  ON p.rancho_id  = ra.rancho_id
LEFT JOIN prenadas pr ON pr.rancho_id = ra.rancho_id
LEFT JOIN muertes  m  ON m.rancho_id  = ra.rancho_id;

COMMENT ON VIEW agrotech.v_indicadores_rancho IS
    'Pantalla Indicadores reproductivos: % prenez, % partos, prolificidad y % mortalidad (GROUP BY).';


-- ---------------------------------------------------------------------
-- 6) v_sabana
-- Pantalla: "Exportar Sabana" (descarga del Excel para el medico /
-- asociacion, router sabana).
-- Que hace: un renglon por animal con las 24 columnas A-X de la Sabana
-- del productor, EN EL MISMO ORDEN. Al final agrega rancho_id y animal_id
-- (no salen en el Excel) para que la app filtre por rancho.
--   Edad en meses = edad en dias / 30 (asi la calcula la Sabana).
--   Tipo de parto / destete: SIMPLE, GEMELAR, TRIPLE, CUADRUPLE, QUINTUPLE,
--   a partir de crias_nacidas / crias_vivas del parto.
-- PENDIENTE BD-01: las columnas B (ADN), K (peso a la evaluacion),
-- L (circunferencia testicular), P y R (folio de registro UNO del padre y
-- la madre) y U (concepcion MN/IA/TE) todavia no existen en el modelo de
-- CORE-01. Se dejan como NULL con su tipo para conservar el orden A-X;
-- en cuanto 01_ddl.sql las agregue, se cambia solo esa linea.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW agrotech.v_sabana AS
WITH pesos AS (
    SELECT pe.animal_id,
           (ARRAY_AGG(pe.peso_kg ORDER BY pe.fecha DESC) FILTER (WHERE pe.tipo = 'nacimiento'))[1] AS peso_nacimiento,
           (ARRAY_AGG(pe.peso_kg ORDER BY pe.fecha DESC) FILTER (WHERE pe.tipo = '120d'))[1]       AS peso_120d,
           (ARRAY_AGG(pe.peso_kg ORDER BY pe.fecha DESC) FILTER (WHERE pe.tipo = '150d'))[1]       AS peso_150d,
           (ARRAY_AGG(pe.peso_kg ORDER BY pe.fecha DESC) FILTER (WHERE pe.tipo = 'destete'))[1]    AS peso_destete,
           (ARRAY_AGG(pe.fecha   ORDER BY pe.fecha DESC) FILTER (WHERE pe.tipo = 'destete'))[1]    AS fecha_pesaje_destete
    FROM agrotech.pesajes pe
    GROUP BY pe.animal_id
)
SELECT
    a.folio                                             AS a_folio,
    NULL::varchar(50)                                   AS b_adn,                  -- PENDIENTE BD-01
    a.siniiga                                           AS c_chip_siniiga,
    a.fecha_nacimiento                                  AS d_fecha_nacimiento,
    COALESCE(n.fecha_destete, ps.fecha_pesaje_destete)  AS e_fecha_destete,
    ROUND((CURRENT_DATE - a.fecha_nacimiento) / 30.0, 2) AS f_edad_meses,
    (CURRENT_DATE - a.fecha_nacimiento)                 AS g_edad_dias,
    ps.peso_nacimiento                                  AS h_peso_nacimiento_kg,
    ps.peso_120d                                        AS i_peso_120d_kg,
    ps.peso_150d                                        AS j_peso_150d_kg,
    NULL::numeric(6,2)                                  AS k_peso_evaluacion_kg,   -- PENDIENTE BD-01
    NULL::numeric(5,1)                                  AS l_circunferencia_testicular_cm, -- PENDIENTE BD-01
    ps.peso_destete                                     AS m_peso_destete_kg,
    CASE COALESCE(n.crias_vivas, n.crias_nacidas)
        WHEN 1 THEN 'SIMPLE'    WHEN 2 THEN 'GEMELAR'
        WHEN 3 THEN 'TRIPLE'    WHEN 4 THEN 'CUADRUPLE'
        WHEN 5 THEN 'QUINTUPLE'
    END                                                 AS n_tipo_destete,
    p.folio                                             AS o_padre,
    NULL::varchar(50)                                   AS p_folio_registro_padre, -- PENDIENTE BD-01
    m.folio                                             AS q_madre,
    NULL::varchar(50)                                   AS r_folio_registro_madre, -- PENDIENTE BD-01
    r.nombre                                            AS s_raza,
    CASE n.crias_nacidas
        WHEN 1 THEN 'SIMPLE'    WHEN 2 THEN 'GEMELAR'
        WHEN 3 THEN 'TRIPLE'    WHEN 4 THEN 'CUADRUPLE'
        WHEN 5 THEN 'QUINTUPLE'
    END                                                 AS t_tipo_parto,
    NULL::varchar(2)                                    AS u_concepcion,           -- PENDIENTE BD-01
    a.color                                             AS v_color,
    upper(a.sexo)                                       AS w_sexo,
    CURRENT_DATE                                        AS x_fecha_corte,
    a.rancho_id                                         AS rancho_id,
    a.animal_id                                         AS animal_id
FROM agrotech.animales a
LEFT JOIN agrotech.razas       r  ON r.raza_id       = a.raza_id
LEFT JOIN agrotech.animales    p  ON p.animal_id     = a.padre_id
LEFT JOIN agrotech.animales    m  ON m.animal_id     = a.madre_id
LEFT JOIN agrotech.nacimientos n  ON n.nacimiento_id = a.nacimiento_id
LEFT JOIN pesos                ps ON ps.animal_id    = a.animal_id;

COMMENT ON VIEW agrotech.v_sabana IS
    'Pantalla Exportar Sabana: 24 columnas A-X del Excel del productor, en orden.';

-- Fin de 02_vistas.sql
