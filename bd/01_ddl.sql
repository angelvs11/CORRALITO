-- =====================================================================
-- CORRALITO / OviApp (AgroTech) - Diseno de Bases de Datos
-- Entregable 3: 01_ddl.sql  (tarjeta Trello BD-01)
--
-- Crea el esquema agrotech completo en PostgreSQL (Neon). Se puede correr
-- desde cero las veces que se quiera: el primer bloque borra y recrea el
-- esquema. Los entregables siguientes (02_vistas.sql, datos de prueba)
-- se ejecutan DESPUES de este archivo.
--
-- Fuente: modelo de CORE-01 (bd/modelo.dbml) y modelos de la app
-- (backend/app/models). Mismos nombres de tablas y columnas.
--
-- CUMPLIMIENTO DE LA RUBRICA
--   * 17 tablas, cada una con llave primaria <tabla>_id de tipo UUID
--     (DEFAULT gen_random_uuid(): el INSERT por SQL no necesita darla).
--   * 1 relacion recursiva:  animales.madre_id / padre_id -> animales.animal_id
--   * 2 relaciones M:N con atributos propios:
--       formulas_ingredientes  (formulas <-> ingredientes,  atributo: porcentaje)
--       precios_ingredientes   (ranchos  <-> ingredientes,  atributo: precio_kg)
--   * 3 catalogos: razas, tipos_evento_sanitario, motivos_baja
--   * Todas las llaves foraneas con ON DELETE explicito:
--       RESTRICT  por defecto (en esta app nada se borra fisicamente),
--       SET NULL  en referencias opcionales,
--       CASCADE   solo en formulas_ingredientes.formula_id (la composicion
--                 de una formula no existe sin su formula).
--   * UNIQUE y NOT NULL donde aplican (folio por rancho, SINIIGA, correo...).
--   * Fechas date / timestamptz; pesos, dinero y porcentajes numeric(p,s).
--   * CHECK de negocio (17 en total), entre ellos:
--       sexo hembra/macho, peso > 0, % de ingrediente entre 0 y 100,
--       crias nacidas entre 1 y 5, crias vivas <= nacidas, un animal no es
--       su propia madre ni su propio padre, destete despues del parto.
-- =====================================================================

-- Borra y vuelve a crear el esquema (permite correr el script desde cero)
DROP SCHEMA IF EXISTS agrotech CASCADE;
CREATE SCHEMA agrotech;
SET search_path TO agrotech, public;


-- ---------------------------------------------------------------------
-- 1) asociaciones
-- Asociacion ganadera. Agrupa ranchos y la usa el rol "asociacion".
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.asociaciones (
    asociacion_id uuid DEFAULT gen_random_uuid() NOT NULL,
    nombre        varchar(150) NOT NULL,
    creado_en     timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_asociaciones PRIMARY KEY (asociacion_id),
    CONSTRAINT uq_asociaciones_nombre UNIQUE (nombre)
);

-- ---------------------------------------------------------------------
-- 2) ranchos
-- Rancho ovino. Es la unidad de aislamiento: casi todas las tablas cuelgan de aqui por rancho_id.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.ranchos (
    rancho_id         uuid DEFAULT gen_random_uuid() NOT NULL,
    asociacion_id     uuid,
    nombre            varchar(150) NOT NULL,
    domicilio         varchar(255),
    municipio         varchar(100),
    estado_geografico varchar(100),
    propietario       varchar(150),
    dias_destete      integer DEFAULT 75 NOT NULL,
    activo            boolean DEFAULT true NOT NULL,
    creado_en         timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_ranchos PRIMARY KEY (rancho_id),
    CONSTRAINT fk_ranchos_asociacion_id FOREIGN KEY (asociacion_id) REFERENCES agrotech.asociaciones (asociacion_id) ON DELETE SET NULL,
    CONSTRAINT ck_ranchos_dias_destete_positivo CHECK (dias_destete > 0)
);

-- ---------------------------------------------------------------------
-- 3) usuarios
-- Usuarios del sistema (productor, trabajador/cuenta rama, asociacion, tecnico).
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.usuarios (
    usuario_id       uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id        uuid,
    asociacion_id    uuid,
    nombre           varchar(150) NOT NULL,
    correo           varchar(200) NOT NULL,
    contrasena_hash  varchar(255) NOT NULL,
    rol              varchar(20) NOT NULL,
    permiso_ver      boolean DEFAULT true NOT NULL,
    permiso_capturar boolean DEFAULT true NOT NULL,
    permiso_editar   boolean DEFAULT true NOT NULL,
    permiso_exportar boolean DEFAULT true NOT NULL,
    activo           boolean DEFAULT true NOT NULL,
    creado_en        timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_usuarios PRIMARY KEY (usuario_id),
    CONSTRAINT uq_usuarios_correo UNIQUE (correo),
    CONSTRAINT fk_usuarios_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_usuarios_asociacion_id FOREIGN KEY (asociacion_id) REFERENCES agrotech.asociaciones (asociacion_id) ON DELETE RESTRICT,
    CONSTRAINT ck_usuarios_rol CHECK (rol IN ('productor', 'trabajador', 'asociacion', 'tecnico'))
);

-- ---------------------------------------------------------------------
-- 4) corrales
-- CATALOGO por rancho: corrales o potreros donde se ubican los animales.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.corrales (
    corral_id   uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id   uuid NOT NULL,
    nombre      varchar(100) NOT NULL,
    descripcion varchar(255),
    CONSTRAINT pk_corrales PRIMARY KEY (corral_id),
    CONSTRAINT uq_corrales_rancho_nombre UNIQUE (rancho_id, nombre),
    CONSTRAINT fk_corrales_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- 5) razas
-- CATALOGO 1 de 3: razas ovinas (en lugar de texto libre).
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.razas (
    raza_id uuid DEFAULT gen_random_uuid() NOT NULL,
    nombre  varchar(80) NOT NULL,
    CONSTRAINT pk_razas PRIMARY KEY (raza_id),
    CONSTRAINT uq_razas_nombre UNIQUE (nombre)
);

-- ---------------------------------------------------------------------
-- 6) tipos_evento_sanitario
-- CATALOGO 2 de 3: vacuna, desparasitacion, tratamiento, etc.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.tipos_evento_sanitario (
    tipo_evento_sanitario_id uuid DEFAULT gen_random_uuid() NOT NULL,
    nombre                   varchar(80) NOT NULL,
    CONSTRAINT pk_tipos_evento_sanitario PRIMARY KEY (tipo_evento_sanitario_id),
    CONSTRAINT uq_tipos_evento_sanitario_nombre UNIQUE (nombre)
);

-- ---------------------------------------------------------------------
-- 7) motivos_baja
-- CATALOGO 3 de 3: razones por las que un animal sale del hato.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.motivos_baja (
    motivo_baja_id uuid DEFAULT gen_random_uuid() NOT NULL,
    nombre         varchar(100) NOT NULL,
    CONSTRAINT pk_motivos_baja PRIMARY KEY (motivo_baja_id),
    CONSTRAINT uq_motivos_baja_nombre UNIQUE (nombre)
);

-- ---------------------------------------------------------------------
-- 8) ingredientes
-- Catalogo global de ingredientes; el % de proteina es fijo.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.ingredientes (
    ingrediente_id uuid DEFAULT gen_random_uuid() NOT NULL,
    nombre         varchar(100) NOT NULL,
    proteina_pct   numeric(5,2) NOT NULL,
    CONSTRAINT pk_ingredientes PRIMARY KEY (ingrediente_id),
    CONSTRAINT uq_ingredientes_nombre UNIQUE (nombre),
    CONSTRAINT ck_ingredientes_proteina_pct CHECK (proteina_pct BETWEEN 0 AND 100)
);

-- ---------------------------------------------------------------------
-- 9) animales
-- Ficha del ovino. RELACION RECURSIVA: madre_id y padre_id apuntan a esta misma tabla. Nunca se borra: se usa estado + fecha_baja.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.animales (
    animal_id           uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id           uuid NOT NULL,
    corral_id           uuid,
    raza_id             uuid,
    nacimiento_id       uuid,
    folio               varchar(50) NOT NULL,
    arete               varchar(50),
    siniiga             varchar(50),
    sexo                varchar(10) NOT NULL,
    color               varchar(50),
    fecha_nacimiento    date,
    madre_id            uuid,
    padre_id            uuid,
    madre_externa       varchar(150),
    padre_externo       varchar(150),
    estado              varchar(10) DEFAULT 'activo' NOT NULL,
    etapa               varchar(30),
    estado_reproductivo varchar(30),
    criador             varchar(150),
    propietario         varchar(150),
    motivo_ingreso      varchar(100),
    foto_url            varchar(500),
    campeonatos         text,
    fecha_baja          date,
    motivo_baja_id      uuid,
    creado_en           timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_animales PRIMARY KEY (animal_id),
    CONSTRAINT uq_animales_rancho_folio UNIQUE (rancho_id, folio),
    CONSTRAINT uq_animales_rancho_arete UNIQUE (rancho_id, arete),
    CONSTRAINT uq_animales_siniiga UNIQUE (siniiga),
    CONSTRAINT fk_animales_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_animales_corral_id FOREIGN KEY (corral_id) REFERENCES agrotech.corrales (corral_id) ON DELETE SET NULL,
    CONSTRAINT fk_animales_raza_id FOREIGN KEY (raza_id) REFERENCES agrotech.razas (raza_id) ON DELETE SET NULL,
    CONSTRAINT fk_animales_madre_id FOREIGN KEY (madre_id) REFERENCES agrotech.animales (animal_id) ON DELETE SET NULL,
    CONSTRAINT fk_animales_padre_id FOREIGN KEY (padre_id) REFERENCES agrotech.animales (animal_id) ON DELETE SET NULL,
    CONSTRAINT fk_animales_motivo_baja_id FOREIGN KEY (motivo_baja_id) REFERENCES agrotech.motivos_baja (motivo_baja_id) ON DELETE SET NULL,
    CONSTRAINT ck_animales_no_es_su_madre CHECK (madre_id IS NULL OR madre_id <> animal_id),
    CONSTRAINT ck_animales_sexo CHECK (sexo IN ('hembra', 'macho')),
    CONSTRAINT ck_animales_no_es_su_padre CHECK (padre_id IS NULL OR padre_id <> animal_id),
    CONSTRAINT ck_animales_baja_despues_de_nacer CHECK (fecha_baja IS NULL OR fecha_nacimiento IS NULL OR fecha_baja >= fecha_nacimiento),
    CONSTRAINT ck_animales_estado CHECK (estado IN ('activo', 'vendido', 'muerto', 'desecho'))
);

-- ---------------------------------------------------------------------
-- 10) nacimientos
-- Parto de una madre. Las crias nacidas se ligan con animales.nacimiento_id.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.nacimientos (
    nacimiento_id  uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id      uuid NOT NULL,
    madre_id       uuid NOT NULL,
    padre_id       uuid,
    fecha_parto    date NOT NULL,
    crias_nacidas  integer NOT NULL,
    crias_vivas    integer,
    fecha_destete  date,
    foto_url       varchar(500),
    observaciones  text,
    registrado_por uuid,
    creado_en      timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_nacimientos PRIMARY KEY (nacimiento_id),
    CONSTRAINT fk_nacimientos_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_nacimientos_madre_id FOREIGN KEY (madre_id) REFERENCES agrotech.animales (animal_id) ON DELETE RESTRICT,
    CONSTRAINT fk_nacimientos_padre_id FOREIGN KEY (padre_id) REFERENCES agrotech.animales (animal_id) ON DELETE SET NULL,
    CONSTRAINT fk_nacimientos_registrado_por FOREIGN KEY (registrado_por) REFERENCES agrotech.usuarios (usuario_id) ON DELETE SET NULL,
    CONSTRAINT ck_nacimientos_destete_despues_del_parto CHECK (fecha_destete IS NULL OR fecha_destete > fecha_parto),
    CONSTRAINT ck_nacimientos_crias_nacidas CHECK (crias_nacidas BETWEEN 1 AND 5),
    CONSTRAINT ck_nacimientos_crias_vivas CHECK (crias_vivas IS NULL OR (crias_vivas >= 0 AND crias_vivas <= crias_nacidas))
);

-- animales y nacimientos se referencian entre si: la FK de la cria a su parto
-- se agrega ya con las dos tablas creadas.
ALTER TABLE agrotech.animales
    ADD CONSTRAINT fk_animales_nacimiento_id FOREIGN KEY (nacimiento_id)
    REFERENCES agrotech.nacimientos (nacimiento_id) ON DELETE SET NULL;

-- ---------------------------------------------------------------------
-- 11) pesajes
-- Pesos de un animal en el tiempo (ganancia diaria = (peso final - peso inicial) / dias).
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.pesajes (
    pesaje_id      uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id      uuid NOT NULL,
    animal_id      uuid NOT NULL,
    fecha          date NOT NULL,
    peso_kg        numeric(6,2) NOT NULL,
    tipo           varchar(30),
    registrado_por uuid,
    creado_en      timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_pesajes PRIMARY KEY (pesaje_id),
    CONSTRAINT fk_pesajes_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_pesajes_animal_id FOREIGN KEY (animal_id) REFERENCES agrotech.animales (animal_id) ON DELETE RESTRICT,
    CONSTRAINT fk_pesajes_registrado_por FOREIGN KEY (registrado_por) REFERENCES agrotech.usuarios (usuario_id) ON DELETE SET NULL,
    CONSTRAINT ck_pesajes_peso_positivo CHECK (peso_kg > 0)
);

-- ---------------------------------------------------------------------
-- 12) eventos_sanitarios
-- Cartilla sanitaria: eventos aplicados a un animal.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.eventos_sanitarios (
    evento_sanitario_id      uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id                uuid NOT NULL,
    animal_id                uuid NOT NULL,
    tipo_evento_sanitario_id uuid NOT NULL,
    fecha                    date NOT NULL,
    producto                 varchar(150),
    dosis                    varchar(80),
    fecha_proxima            date,
    observaciones            text,
    registrado_por           uuid,
    creado_en                timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_eventos_sanitarios PRIMARY KEY (evento_sanitario_id),
    CONSTRAINT fk_eventos_sanitarios_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_eventos_sanitarios_animal_id FOREIGN KEY (animal_id) REFERENCES agrotech.animales (animal_id) ON DELETE RESTRICT,
    CONSTRAINT fk_eventos_sanitarios_tipo_evento_sanitario_id FOREIGN KEY (tipo_evento_sanitario_id) REFERENCES agrotech.tipos_evento_sanitario (tipo_evento_sanitario_id) ON DELETE RESTRICT,
    CONSTRAINT fk_eventos_sanitarios_registrado_por FOREIGN KEY (registrado_por) REFERENCES agrotech.usuarios (usuario_id) ON DELETE SET NULL,
    CONSTRAINT ck_eventos_sanitarios_proxima_despues CHECK (fecha_proxima IS NULL OR fecha_proxima >= fecha)
);

-- ---------------------------------------------------------------------
-- 13) bajas
-- Salida de un animal del hato (venta, muerte, desecho). El animal no se borra.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.bajas (
    baja_id        uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id      uuid NOT NULL,
    animal_id      uuid NOT NULL,
    motivo_baja_id uuid,
    fecha          date NOT NULL,
    tipo           varchar(10) NOT NULL,
    detalle        text,
    precio         numeric(10,2),
    comprador      varchar(150),
    registrado_por uuid,
    creado_en      timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_bajas PRIMARY KEY (baja_id),
    CONSTRAINT fk_bajas_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_bajas_animal_id FOREIGN KEY (animal_id) REFERENCES agrotech.animales (animal_id) ON DELETE RESTRICT,
    CONSTRAINT fk_bajas_motivo_baja_id FOREIGN KEY (motivo_baja_id) REFERENCES agrotech.motivos_baja (motivo_baja_id) ON DELETE SET NULL,
    CONSTRAINT fk_bajas_registrado_por FOREIGN KEY (registrado_por) REFERENCES agrotech.usuarios (usuario_id) ON DELETE SET NULL,
    CONSTRAINT ck_bajas_tipo CHECK (tipo IN ('vendido', 'muerto', 'desecho')),
    CONSTRAINT ck_bajas_precio_no_negativo CHECK (precio IS NULL OR precio >= 0)
);

-- ---------------------------------------------------------------------
-- 14) formulas
-- Formula (racion) de alimentacion de un rancho.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.formulas (
    formula_id  uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id   uuid NOT NULL,
    nombre      varchar(150) NOT NULL,
    descripcion varchar(255),
    creado_en   timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_formulas PRIMARY KEY (formula_id),
    CONSTRAINT fk_formulas_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- 15) formulas_ingredientes
-- RELACION M:N formulas <-> ingredientes, con atributo propio: porcentaje de inclusion.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.formulas_ingredientes (
    formula_ingrediente_id uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id              uuid NOT NULL,
    formula_id             uuid NOT NULL,
    ingrediente_id         uuid NOT NULL,
    porcentaje             numeric(5,2) NOT NULL,
    CONSTRAINT pk_formulas_ingredientes PRIMARY KEY (formula_ingrediente_id),
    CONSTRAINT uq_formula_ingrediente UNIQUE (formula_id, ingrediente_id),
    CONSTRAINT fk_formulas_ingredientes_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_formulas_ingredientes_formula_id FOREIGN KEY (formula_id) REFERENCES agrotech.formulas (formula_id) ON DELETE CASCADE,
    CONSTRAINT fk_formulas_ingredientes_ingrediente_id FOREIGN KEY (ingrediente_id) REFERENCES agrotech.ingredientes (ingrediente_id) ON DELETE RESTRICT,
    CONSTRAINT ck_formulas_ingredientes_porcentaje CHECK (porcentaje BETWEEN 0 AND 100)
);

-- ---------------------------------------------------------------------
-- 16) precios_ingredientes
-- RELACION M:N ranchos <-> ingredientes, con atributo propio: precio_kg que edita cada productor.
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.precios_ingredientes (
    precio_ingrediente_id uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id             uuid NOT NULL,
    ingrediente_id        uuid NOT NULL,
    precio_kg             numeric(10,2) NOT NULL,
    CONSTRAINT pk_precios_ingredientes PRIMARY KEY (precio_ingrediente_id),
    CONSTRAINT uq_precios_rancho_ingrediente UNIQUE (rancho_id, ingrediente_id),
    CONSTRAINT fk_precios_ingredientes_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_precios_ingredientes_ingrediente_id FOREIGN KEY (ingrediente_id) REFERENCES agrotech.ingredientes (ingrediente_id) ON DELETE RESTRICT,
    CONSTRAINT ck_precios_ingredientes_precio_no_negativo CHECK (precio_kg >= 0)
);

-- ---------------------------------------------------------------------
-- 17) bitacora_correcciones
-- Bitacora de correcciones hechas por asociacion/tecnico (valor anterior, nuevo, motivo, usuario, fecha).
-- ---------------------------------------------------------------------
CREATE TABLE agrotech.bitacora_correcciones (
    bitacora_correccion_id uuid DEFAULT gen_random_uuid() NOT NULL,
    rancho_id              uuid NOT NULL,
    usuario_id             uuid NOT NULL,
    tabla                  varchar(60) NOT NULL,
    registro_id            uuid NOT NULL,
    campo                  varchar(60) NOT NULL,
    valor_anterior         text,
    valor_nuevo            text,
    motivo                 text NOT NULL,
    foto_evidencia_url     varchar(500),
    fecha                  timestamptz DEFAULT now() NOT NULL,
    CONSTRAINT pk_bitacora_correcciones PRIMARY KEY (bitacora_correccion_id),
    CONSTRAINT fk_bitacora_correcciones_rancho_id FOREIGN KEY (rancho_id) REFERENCES agrotech.ranchos (rancho_id) ON DELETE RESTRICT,
    CONSTRAINT fk_bitacora_correcciones_usuario_id FOREIGN KEY (usuario_id) REFERENCES agrotech.usuarios (usuario_id) ON DELETE RESTRICT
);

-- ---------------------------------------------------------------------
-- Indices de busqueda (las UNIQUE ya crean su propio indice)
-- ---------------------------------------------------------------------
CREATE INDEX ix_ranchos_asociacion_id ON agrotech.ranchos (asociacion_id);
CREATE INDEX ix_usuarios_asociacion_id ON agrotech.usuarios (asociacion_id);
CREATE INDEX ix_usuarios_rancho_id ON agrotech.usuarios (rancho_id);
CREATE INDEX ix_corrales_rancho_id ON agrotech.corrales (rancho_id);
CREATE INDEX ix_animales_madre_id ON agrotech.animales (madre_id);
CREATE INDEX ix_animales_nacimiento_id ON agrotech.animales (nacimiento_id);
CREATE INDEX ix_animales_padre_id ON agrotech.animales (padre_id);
CREATE INDEX ix_animales_rancho_id ON agrotech.animales (rancho_id);
CREATE INDEX ix_nacimientos_fecha_parto ON agrotech.nacimientos (fecha_parto);
CREATE INDEX ix_nacimientos_madre_id ON agrotech.nacimientos (madre_id);
CREATE INDEX ix_nacimientos_rancho_id ON agrotech.nacimientos (rancho_id);
CREATE INDEX ix_pesajes_animal_id ON agrotech.pesajes (animal_id);
CREATE INDEX ix_pesajes_rancho_id ON agrotech.pesajes (rancho_id);
CREATE INDEX ix_eventos_sanitarios_animal_id ON agrotech.eventos_sanitarios (animal_id);
CREATE INDEX ix_eventos_sanitarios_rancho_id ON agrotech.eventos_sanitarios (rancho_id);
CREATE INDEX ix_bajas_animal_id ON agrotech.bajas (animal_id);
CREATE INDEX ix_bajas_rancho_id ON agrotech.bajas (rancho_id);
CREATE INDEX ix_formulas_rancho_id ON agrotech.formulas (rancho_id);
CREATE INDEX ix_formulas_ingredientes_formula_id ON agrotech.formulas_ingredientes (formula_id);
CREATE INDEX ix_formulas_ingredientes_rancho_id ON agrotech.formulas_ingredientes (rancho_id);
CREATE INDEX ix_precios_ingredientes_rancho_id ON agrotech.precios_ingredientes (rancho_id);
CREATE INDEX ix_bitacora_correcciones_rancho_id ON agrotech.bitacora_correcciones (rancho_id);

-- ---------------------------------------------------------------------
-- Verificacion del usuario conectado (captura "whoami" para el diccionario).
-- Ejecutar por separado, despues del script:
--
--   SELECT current_user AS whoami, current_database() AS base_de_datos, now() AS fecha;
-- ---------------------------------------------------------------------
