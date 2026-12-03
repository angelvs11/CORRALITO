# Matriz pantalla → vista (BD-02)

Entregable 4 del proyecto de Diseño de Bases de Datos. Va dentro del diccionario de datos (BD-03).

- Vistas definidas en `bd/02_vistas.sql`, esquema `agrotech`.
- Pantallas: mockups del núcleo (SETUP-04, `docs/mockups/nucleo/`) y plantillas de `backend/app/templates/`.
- Filtro de la app: toda consulta lleva `WHERE rancho_id = :rancho` (el rancho activo del usuario en sesión). Los roles `asociacion` y `tecnico` usan `WHERE rancho_id IN (:ranchos)`.

| # | Pantalla (mockup / ruta) | Vista | Columnas que usa | Filtro de la app |
|---|---|---|---|---|
| 1 | Mis animales / Inventario (03-lista-animales, `/animales`, `animales/lista.html`) | `v_inventario_rancho` | animal_id, folio, arete, siniiga, raza, sexo, categoria, edad_meses | `WHERE rancho_id = :rancho` (opcional `AND (folio ILIKE :busqueda OR arete ILIKE :busqueda OR siniiga ILIKE :busqueda)`) `ORDER BY folio` |
| 2 | Inicio: tarjeta Inventario (02-menu-inicio, `/`, `inicio/inicio.html`) | `v_inventario_rancho` | sexo, categoria (conteo) | `WHERE rancho_id = :rancho GROUP BY sexo, categoria` |
| 3 | Registrar parto: selector de madre y padre (07-registrar-parto, `/nacimientos`) | `v_inventario_rancho` | animal_id, folio, sexo, categoria | Madre: `WHERE rancho_id = :rancho AND categoria = 'hembra reproductora'`; padre: `WHERE rancho_id = :rancho AND categoria = 'semental'` |
| 4 | Ficha del animal, hembra y macho (04-ficha-hembra, 05-ficha-macho, `/animales/{id}`, `animales/ficha.html`) | `v_ficha_animal` | folio, arete, siniiga, sexo, raza, color, fecha_nacimiento, edad_dias, edad_meses, etapa, estado_reproductivo, estado, fecha_baja, motivo_baja, criador, propietario, motivo_ingreso, foto_url, madre_folio, padre_folio, ultimo_peso_fecha, ultimo_peso_kg | `WHERE rancho_id = :rancho AND animal_id = :animal` |
| 5 | Genealogía (06-genealogia) | `v_ficha_animal` | animal_id, folio, sexo, madre_id, madre_folio, padre_id, padre_folio | `WHERE rancho_id = :rancho AND animal_id = :animal` (se repite con madre_id y padre_id para subir de generación) |
| 6 | Ficha del animal: sección Pesajes (historial y ganancia diaria) | `v_pesajes_animal` | numero_pesaje, fecha, tipo, peso_kg, dias_transcurridos, ganancia_kg, ganancia_diaria_kg | `WHERE rancho_id = :rancho AND animal_id = :animal ORDER BY numero_pesaje` |
| 7 | Destete y tarjeta Destete del Inicio (`/destete`) | `v_alertas_destete` | folio, sexo, madre_folio, edad_dias, fecha_destete_programada, dias_para_destete, estado_alerta | `WHERE rancho_id = :rancho ORDER BY dias_para_destete` |
| 8 | Indicadores reproductivos y su tarjeta del Inicio (`/indicadores`, `indicadores/detalle.html`) | `v_indicadores_rancho` | hembras_expuestas, hembras_prenadas, hembras_paridas, partos, crias_nacidas, crias_muertas, porcentaje_prenez, porcentaje_partos, prolificidad, porcentaje_mortalidad | `WHERE rancho_id = :rancho` |
| 9 | Exportar Sábana a Excel (router `sabana`) | `v_sabana` | a_folio, b_adn, c_chip_siniiga, d_fecha_nacimiento, e_fecha_destete, f_edad_meses, g_edad_dias, h_peso_nacimiento_kg, i_peso_120d_kg, j_peso_150d_kg, k_peso_evaluacion_kg, l_circunferencia_testicular_cm, m_peso_destete_kg, n_tipo_destete, o_padre, p_folio_registro_padre, q_madre, r_folio_registro_madre, s_raza, t_tipo_parto, u_concepcion, v_color, w_sexo, x_fecha_corte (A–X) | `WHERE rancho_id = :rancho` (opcional `AND d_fecha_nacimiento BETWEEN :desde AND :hasta`) `ORDER BY a_folio` |

## Comprobación de la regla del curso

| Vista | Pantallas que alimenta |
|---|---|
| `v_inventario_rancho` | 1, 2, 3 |
| `v_ficha_animal` | 4, 5 |
| `v_pesajes_animal` (ventana `LAG ... OVER`) | 6 |
| `v_alertas_destete` | 7 |
| `v_indicadores_rancho` (`GROUP BY`) | 8 |
| `v_sabana` | 9 |

- Ninguna vista se queda sin pantalla y ninguna de estas pantallas con datos se queda sin vista.
- **Login** (01-login) no muestra datos del rancho: solo valida usuario y contraseña. Por eso no necesita vista.

## Pendiente de BD-01

En `v_sabana`, estas columnas salen como `NULL` porque todavía no existen en el modelo: B (ADN), K (peso a la evaluación), L (circunferencia testicular), P y R (folio de registro UNO del padre y la madre) y U (concepción MN/IA/TE). Cuando `01_ddl.sql` las agregue, se cambia solo esa línea de la vista.
