-- =====================================================================
-- FERRE-INVERSIONES PEREZ C.A.
-- Sistema Web de Gestion de Inventario e Inteligencia Artificial RAG
--
-- Inicializacion de las dos bases de datos definidas en el MER:
--   1) ferreteria_rag      -> catalogo de productos e insumos del motor RAG
--   2) ferreteria_usuarios -> usuarios, roles y bitacora de auditoria
--
-- IMPORTANTE: este script es ejecutado por la imagen oficial de PostgreSQL
-- unicamente cuando el volumen "postgres_data" se crea por primera vez.
-- Para reaplicarlo: docker compose down -v && docker compose up -d
-- =====================================================================

-- =====================================================================
-- 1. CREACION DE LAS DOS BASES DE DATOS
--    (psql ejecuta en autocommit, por eso CREATE DATABASE es valido aqui)
-- =====================================================================

CREATE DATABASE ferreteria_rag;
CREATE DATABASE ferreteria_usuarios;


-- =====================================================================
-- 1.b ROL DE APLICACION CON MINIMO PRIVILEGIO (RNF-02)
--     La API nunca se conecta con la cuenta de superusuario: usa
--     "app_ferreteria", que solo puede leer y escribir datos. No puede
--     crear, alterar ni eliminar objetos, ni cambiar permisos.
--     La contrasena llega por variable de entorno desde .env y no se
--     escribe en el repositorio.
-- =====================================================================

\set app_password `printf '%s' "${APP_DB_PASSWORD:-}"`
\set app_password_valida `[ ${#APP_DB_PASSWORD} -ge 16 ] && echo 1 || echo 0`

\if :app_password_valida
\else
\echo '*** ERROR: APP_DB_PASSWORD no definida o con menos de 16 caracteres ***'
\quit 1
\endif

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_ferreteria') THEN
        CREATE ROLE app_ferreteria LOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    END IF;
END
$$;

ALTER ROLE app_ferreteria WITH PASSWORD :'app_password';

-- Limites defensivos: una consulta lenta no puede bloquear el servicio.
ALTER ROLE app_ferreteria SET statement_timeout = '15s';
ALTER ROLE app_ferreteria SET idle_in_transaction_session_timeout = '30s';


-- =====================================================================
-- 2. BASE DE DATOS PRINCIPAL: ferreteria_rag
--    Contiene el catalogo que consume el motor RAG.
-- =====================================================================

\connect ferreteria_rag

-- Extension de vectores: solo se instala en la base que la utiliza.
CREATE EXTENSION IF NOT EXISTS vector;

-- Extension para busqueda rapida por texto (RF-04.3).
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Tabla: archivos_subidos
-- Registra cada catalogo de proveedor procesado por el motor ETL.
CREATE TABLE archivos_subidos (
    id_archivo SERIAL PRIMARY KEY,
    nombre VARCHAR(255) NOT NULL,
    tipo VARCHAR(100) NOT NULL,
    fecha_de_subida TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ruta TEXT,
    hash_sha256 CHAR(64),
    tamano_bytes BIGINT NOT NULL DEFAULT 0
        CONSTRAINT chk_archivos_tamano CHECK (tamano_bytes >= 0),
    estado VARCHAR(20) NOT NULL DEFAULT 'pendiente'
        CONSTRAINT chk_archivos_estado
        CHECK (estado IN ('pendiente', 'procesando', 'ok', 'parcial', 'error', 'rechazado')),
    filas_ok INT NOT NULL DEFAULT 0
        CONSTRAINT chk_archivos_filas_ok CHECK (filas_ok >= 0),
    filas_error INT NOT NULL DEFAULT 0
        CONSTRAINT chk_archivos_filas_error CHECK (filas_error >= 0),
    detalle TEXT,
    id_usuario INT,
    id_proveedor INT,
    vendedor_nombre VARCHAR(255),
    vendedor_telefono VARCHAR(40),
    vendedor_correo VARCHAR(255),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    nota_proveedor TEXT,
    observacion_comercial TEXT,
    terminado_en TIMESTAMPTZ,
    -- Token de un solo uso de la previsualizacion diferida. Lo asigna la
    -- aplicacion al confirmar la carga; queda NULL en los catalogos ya
    -- procesados y en las cargas directas.
    token_confirmacion UUID UNIQUE
);

CREATE INDEX idx_archivos_hash ON archivos_subidos (hash_sha256);
CREATE INDEX idx_archivos_fecha ON archivos_subidos (fecha_de_subida DESC);
CREATE INDEX idx_archivos_token_pendiente
    ON archivos_subidos (token_confirmacion)
    WHERE estado = 'pendiente' AND token_confirmacion IS NOT NULL;

-- Tabla: proveedores
-- Identidad, contacto y condiciones comerciales (migracion 7_0). El plazo
-- de entrega es la promesa del proveedor; las compras reales lo contrastan.
CREATE TABLE proveedores (
    id_proveedores SERIAL PRIMARY KEY,
    nombre VARCHAR(255) NOT NULL,
    rif VARCHAR(20),
    direccion TEXT,
    telefono VARCHAR(40),
    correo VARCHAR(255),
    vendedor VARCHAR(255),
    telefono_vendedor VARCHAR(40),
    correo_vendedor VARCHAR(255),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    plazo_entrega_dias SMALLINT
        CONSTRAINT chk_proveedores_plazo
        CHECK (plazo_entrega_dias IS NULL OR plazo_entrega_dias >= 0),
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Evita proveedores duplicados por diferencias de mayusculas.
CREATE UNIQUE INDEX uq_proveedores_nombre_lower
    ON proveedores (LOWER(nombre));

ALTER TABLE archivos_subidos
    ADD CONSTRAINT fk_archivos_proveedor
    FOREIGN KEY (id_proveedor) REFERENCES proveedores(id_proveedores)
    ON DELETE SET NULL;

CREATE INDEX idx_archivos_proveedor
    ON archivos_subidos (id_proveedor, fecha_de_subida DESC);

-- Tabla: categoria
-- Admite jerarquia (id_padre) y sinonimos para ampliar la busqueda sin
-- inventar productos.
CREATE TABLE categoria (
    id_categoria SERIAL PRIMARY KEY,
    nombre VARCHAR(100) NOT NULL UNIQUE,
    id_padre INT,
    sinonimos TEXT,

    CONSTRAINT fk_categoria_padre
        FOREIGN KEY (id_padre) REFERENCES categoria(id_categoria)
        ON DELETE SET NULL
);

-- Tabla: productos
-- Campos tecnicos del RF-04.2. IVA fijo en 16% y stock por defecto en 0.
-- Las columnas de la migracion 7_0 describen moneda, presentacion, politica
-- de reorden y el estado del vector; el ETL actual las deja en su valor por
-- defecto y siguen siendo validas.
CREATE TABLE productos (
    id SERIAL PRIMARY KEY,
    id_archivo INT,
    id_proveedor INT,
    id_categoria INT,
    codigo VARCHAR(50) UNIQUE,
    codigo_interno VARCHAR(50),
    nombre VARCHAR(255) NOT NULL,
    marca VARCHAR(100),
    precio NUMERIC(10, 2) NOT NULL CHECK (precio >= 0),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    IVA NUMERIC(5, 2) NOT NULL DEFAULT 16.00 CHECK (IVA = 16.00),
    descuentos NUMERIC(10, 2) NOT NULL DEFAULT 0.00 CHECK (descuentos >= 0),
    descripcion TEXT,
    unidad_medida VARCHAR(30),
    presentacion VARCHAR(120),
    stock INT NOT NULL DEFAULT 0 CHECK (stock >= 0),
    punto_reorden INT
        CONSTRAINT chk_productos_punto_reorden
        CHECK (punto_reorden IS NULL OR punto_reorden >= 0),
    observacion_comercial TEXT,
    ubicacion VARCHAR(80),
    -- Ubicacion de la ficha dentro del catalogo de origen (migracion 17_0):
    -- pagina en PDF, hoja/fila en XLSX. NULL si el formato no permite
    -- posicionar o el catalogo es anterior a esa version.
    origen_ubicacion JSONB,
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    descripcion_vectorial vector(384),
    modelo_embedding VARCHAR(80),
    vectorizado_en TIMESTAMPTZ,
    -- Texto indexado del Buscador Comercial (migraciones 9_0 y 14_0): se
    -- recalcula solo con el diccionario espanol y nunca se escribe a mano.
    -- Los pesos A/B/C/D hacen que el nombre pese mas que la descripcion.
    texto_busqueda tsvector
        GENERATED ALWAYS AS (
            setweight(
                to_tsvector('spanish'::regconfig, coalesce(nombre, '')),
                'A'
            ) ||
            setweight(
                to_tsvector(
                    'spanish'::regconfig,
                    coalesce(codigo, '') || ' ' ||
                    coalesce(codigo_interno, '') || ' ' ||
                    coalesce(marca, '')
                ),
                'B'
            ) ||
            setweight(
                to_tsvector(
                    'spanish'::regconfig,
                    coalesce(presentacion, '') || ' ' ||
                    coalesce(unidad_medida, '')
                ),
                'C'
            ) ||
            setweight(
                to_tsvector(
                    'spanish'::regconfig,
                    coalesce(descripcion, '') || ' ' ||
                    coalesce(ubicacion, '')
                ),
                'D'
            )
        ) STORED,

    CONSTRAINT fk_productos_archivo
        FOREIGN KEY (id_archivo) REFERENCES archivos_subidos(id_archivo)
        ON DELETE SET NULL,
    CONSTRAINT fk_productos_proveedor
        FOREIGN KEY (id_proveedor) REFERENCES proveedores(id_proveedores)
        ON DELETE SET NULL,
    CONSTRAINT fk_productos_categoria
        FOREIGN KEY (id_categoria) REFERENCES categoria(id_categoria)
        ON DELETE SET NULL
);

-- Codigo interno de la ferreteria: unico solo cuando esta informado.
CREATE UNIQUE INDEX uq_productos_codigo_interno
    ON productos (codigo_interno)
    WHERE codigo_interno IS NOT NULL;

-- Filtros del asistente por proveedor y categoria.
CREATE INDEX idx_productos_proveedor ON productos (id_proveedor);
CREATE INDEX idx_productos_categoria ON productos (id_categoria);

-- Reconciliacion de la vectorizacion: encontrar rapido lo que falta.
CREATE INDEX idx_productos_sin_vector
    ON productos (id)
    WHERE descripcion_vectorial IS NULL;

-- Busqueda rapida por nombre, marca y descripcion (RF-04.3).
CREATE INDEX idx_productos_nombre_trgm
    ON productos USING gin (nombre gin_trgm_ops);
CREATE INDEX idx_productos_marca_trgm
    ON productos USING gin (marca gin_trgm_ops);
CREATE INDEX idx_productos_descripcion_trgm
    ON productos USING gin (descripcion gin_trgm_ops);

-- Busqueda por coincidencia parcial en codigo, proveedor y categoria
-- (Buscador Comercial, migracion 9_0).
CREATE INDEX idx_productos_codigo_trgm
    ON productos USING gin (codigo gin_trgm_ops);
CREATE INDEX idx_proveedores_nombre_trgm
    ON proveedores USING gin (nombre gin_trgm_ops);
CREATE INDEX idx_categoria_nombre_trgm
    ON categoria USING gin (nombre gin_trgm_ops);

-- Busqueda full-text en espanol: tsvector @@ plainto_tsquery (RF-03.2).
CREATE INDEX idx_productos_texto_busqueda
    ON productos USING gin (texto_busqueda);

-- Busqueda vectorial por distancia de coseno (RF-03.2, Semana 4).
CREATE INDEX idx_productos_descripcion_vectorial
    ON productos USING hnsw (descripcion_vectorial vector_cosine_ops);

-- =====================================================================
-- 2.b MODELO DE CONSULTA DEL ASISTENTE (migracion 7_0)
--     Comparar precios y plazos entre proveedores, saber a quien se le
--     compra y que se esta agotando requiere hechos, no solo la ficha
--     del catalogo.
-- =====================================================================

-- Tabla: producto_proveedor
-- Oferta de un proveedor para un producto. Es la tabla que permite
-- responder "quien lo tiene mas barato" y "en cuantos dias llega".
CREATE TABLE producto_proveedor (
    id SERIAL PRIMARY KEY,
    id_producto INT NOT NULL,
    id_proveedor INT NOT NULL,
    codigo_proveedor VARCHAR(50) NOT NULL,
    precio NUMERIC(12, 2) NOT NULL
        CONSTRAINT chk_oferta_precio CHECK (precio >= 0),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    iva NUMERIC(5, 2) NOT NULL DEFAULT 0.00
        CONSTRAINT chk_oferta_iva CHECK (iva >= 0 AND iva <= 100),
    iva_incluido BOOLEAN,
    descuento NUMERIC(10, 2)
        CONSTRAINT chk_oferta_descuento CHECK (descuento IS NULL OR descuento >= 0),
    cantidad_disponible_proveedor INT
        CONSTRAINT chk_oferta_disponibilidad CHECK (
            cantidad_disponible_proveedor IS NULL OR cantidad_disponible_proveedor >= 0
        ),
    politica_ventas TEXT,
    plazo_entrega_dias SMALLINT
        CONSTRAINT chk_oferta_plazo
        CHECK (plazo_entrega_dias IS NULL OR plazo_entrega_dias >= 0),
    tiempo_reposicion_dias SMALLINT
        CONSTRAINT chk_oferta_reposicion
        CHECK (tiempo_reposicion_dias IS NULL OR tiempo_reposicion_dias >= 0),
    cantidad_minima INT NOT NULL DEFAULT 1
        CONSTRAINT chk_oferta_cantidad CHECK (cantidad_minima > 0),
    disponible BOOLEAN DEFAULT TRUE,
    es_preferido BOOLEAN NOT NULL DEFAULT FALSE,
    fecha_cotizacion DATE NOT NULL DEFAULT CURRENT_DATE,
    vigente_desde DATE,
    vigente_hasta DATE,
    id_archivo INT,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_oferta_producto
        FOREIGN KEY (id_producto) REFERENCES productos(id)
        ON DELETE CASCADE,
    CONSTRAINT fk_oferta_proveedor
        FOREIGN KEY (id_proveedor) REFERENCES proveedores(id_proveedores)
        ON DELETE CASCADE,
    CONSTRAINT fk_oferta_archivo
        FOREIGN KEY (id_archivo) REFERENCES archivos_subidos(id_archivo)
        ON DELETE SET NULL,
    CONSTRAINT uq_oferta_proveedor_codigo
        UNIQUE (id_proveedor, codigo_proveedor),
    CONSTRAINT uq_oferta_producto_proveedor
        UNIQUE (id_producto, id_proveedor),
    CONSTRAINT chk_oferta_vigencia CHECK (
        vigente_hasta IS NULL OR vigente_desde IS NULL
        OR vigente_hasta >= vigente_desde
    )
);

CREATE INDEX idx_oferta_producto_precio
    ON producto_proveedor (id_producto, precio);
CREATE INDEX idx_oferta_precio ON producto_proveedor (precio);
CREATE INDEX idx_oferta_plazo ON producto_proveedor (plazo_entrega_dias);
CREATE INDEX idx_oferta_proveedor ON producto_proveedor (id_proveedor);

-- Tabla: historial_precios
-- Precio de cada oferta en el tiempo: tendencias y "mas barato hoy".
CREATE TABLE historial_precios (
    id BIGSERIAL PRIMARY KEY,
    id_oferta INT NOT NULL,
    precio NUMERIC(12, 2) NOT NULL
        CONSTRAINT chk_historial_precio CHECK (precio >= 0),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    iva NUMERIC(5, 2) NOT NULL DEFAULT 0.00
        CONSTRAINT chk_historial_iva CHECK (iva >= 0 AND iva <= 100),
    iva_incluido BOOLEAN,
    descuento NUMERIC(10, 2)
        CONSTRAINT chk_historial_descuento CHECK (descuento IS NULL OR descuento >= 0),
    cantidad_disponible_proveedor INT
        CONSTRAINT chk_historial_disponibilidad CHECK (
            cantidad_disponible_proveedor IS NULL OR cantidad_disponible_proveedor >= 0
        ),
    politica_ventas TEXT,
    registrado_en DATE NOT NULL DEFAULT CURRENT_DATE,
    id_archivo INT,

    CONSTRAINT fk_historial_oferta
        FOREIGN KEY (id_oferta) REFERENCES producto_proveedor(id)
        ON DELETE CASCADE,
    CONSTRAINT fk_historial_archivo
        FOREIGN KEY (id_archivo) REFERENCES archivos_subidos(id_archivo)
        ON DELETE SET NULL
);

CREATE INDEX idx_historial_oferta_fecha
    ON historial_precios (id_oferta, registrado_en DESC);

-- Tabla: compras
-- Ordenes de compra: base objetiva de puntualidad y cumplimiento.
CREATE TABLE compras (
    id_compra SERIAL PRIMARY KEY,
    id_proveedor INT NOT NULL,
    numero_factura VARCHAR(60),
    fecha_compra DATE NOT NULL DEFAULT CURRENT_DATE,
    fecha_entrega_estimada DATE,
    fecha_entrega_real DATE,
    monto_total NUMERIC(14, 2)
        CONSTRAINT chk_compra_monto
        CHECK (monto_total IS NULL OR monto_total >= 0),
    moneda CHAR(3) NOT NULL DEFAULT 'USD',
    estado VARCHAR(20) NOT NULL DEFAULT 'recibida'
        CONSTRAINT chk_compra_estado
        CHECK (estado IN ('pendiente', 'recibida', 'parcial', 'anulada')),
    observacion TEXT,
    id_usuario INT,

    CONSTRAINT fk_compra_proveedor
        FOREIGN KEY (id_proveedor) REFERENCES proveedores(id_proveedores)
        ON DELETE RESTRICT,
    CONSTRAINT chk_compra_fechas CHECK (
        fecha_entrega_real IS NULL OR fecha_entrega_real >= fecha_compra
    )
);

CREATE INDEX idx_compras_proveedor_fecha
    ON compras (id_proveedor, fecha_compra DESC);

-- Tabla: detalle_compra
CREATE TABLE detalle_compra (
    id_detalle SERIAL PRIMARY KEY,
    id_compra INT NOT NULL,
    id_producto INT NOT NULL,
    cantidad_solicitada INT NOT NULL
        CONSTRAINT chk_detalle_solicitada CHECK (cantidad_solicitada > 0),
    cantidad_recibida INT NOT NULL DEFAULT 0
        CONSTRAINT chk_detalle_recibida CHECK (cantidad_recibida >= 0),
    precio_unitario NUMERIC(12, 2) NOT NULL
        CONSTRAINT chk_detalle_precio CHECK (precio_unitario >= 0),

    CONSTRAINT fk_detalle_compra
        FOREIGN KEY (id_compra) REFERENCES compras(id_compra)
        ON DELETE CASCADE,
    CONSTRAINT fk_detalle_producto
        FOREIGN KEY (id_producto) REFERENCES productos(id)
        ON DELETE RESTRICT,
    CONSTRAINT uq_detalle_compra_producto
        UNIQUE (id_compra, id_producto),
    CONSTRAINT chk_detalle_recibida_max
        CHECK (cantidad_recibida <= cantidad_solicitada)
);

CREATE INDEX idx_detalle_producto ON detalle_compra (id_producto);

-- Tabla: evaluacion_proveedor
-- Calidad y cumplimiento percibidos (1 a 5), una por compra.
CREATE TABLE evaluacion_proveedor (
    id SERIAL PRIMARY KEY,
    id_proveedor INT NOT NULL,
    id_compra INT,
    fecha DATE NOT NULL DEFAULT CURRENT_DATE,
    calidad SMALLINT
        CONSTRAINT chk_evaluacion_calidad CHECK (calidad BETWEEN 1 AND 5),
    cumplimiento SMALLINT
        CONSTRAINT chk_evaluacion_cumplimiento
        CHECK (cumplimiento BETWEEN 1 AND 5),
    observacion TEXT,
    id_usuario INT,

    CONSTRAINT fk_evaluacion_proveedor
        FOREIGN KEY (id_proveedor) REFERENCES proveedores(id_proveedores)
        ON DELETE CASCADE,
    CONSTRAINT fk_evaluacion_compra
        FOREIGN KEY (id_compra) REFERENCES compras(id_compra)
        ON DELETE SET NULL,
    CONSTRAINT uq_evaluacion_compra UNIQUE (id_compra)
);

CREATE INDEX idx_evaluacion_proveedor
    ON evaluacion_proveedor (id_proveedor, fecha DESC);

-- Tabla: stock_movimientos
-- Entradas, salidas y ajustes: base del consumo y de las alertas.
CREATE TABLE stock_movimientos (
    id BIGSERIAL PRIMARY KEY,
    id_producto INT NOT NULL,
    tipo VARCHAR(20) NOT NULL
        CONSTRAINT chk_movimiento_tipo
        CHECK (tipo IN ('entrada', 'salida', 'ajuste', 'devolucion')),
    cantidad INT NOT NULL
        CONSTRAINT chk_movimiento_cantidad CHECK (cantidad <> 0),
    motivo VARCHAR(120),
    referencia VARCHAR(60),
    ocurrido_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    id_usuario INT,

    CONSTRAINT fk_movimiento_producto
        FOREIGN KEY (id_producto) REFERENCES productos(id)
        ON DELETE CASCADE
);

CREATE INDEX idx_movimiento_producto_fecha
    ON stock_movimientos (id_producto, ocurrido_en DESC);
CREATE INDEX idx_movimiento_fecha
    ON stock_movimientos (ocurrido_en DESC);

-- Tabla: configuracion_stock
-- Una sola fila: umbral global y dias de cobertura para la alerta.
CREATE TABLE configuracion_stock (
    id SMALLINT PRIMARY KEY DEFAULT 1
        CONSTRAINT chk_configuracion_unica CHECK (id = 1),
    stock_minimo_global INT NOT NULL DEFAULT 5
        CONSTRAINT chk_configuracion_minimo CHECK (stock_minimo_global >= 0),
    dias_cobertura_alerta SMALLINT NOT NULL DEFAULT 15
        CONSTRAINT chk_configuracion_dias CHECK (dias_cobertura_alerta > 0),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO configuracion_stock (id) VALUES (1);

-- Tabla: producto_alias
-- "mazo" debe encontrar "martillo" sin que el asistente invente productos.
CREATE TABLE producto_alias (
    id SERIAL PRIMARY KEY,
    id_producto INT NOT NULL,
    termino VARCHAR(120) NOT NULL,
    origen VARCHAR(30) NOT NULL DEFAULT 'manual'
        CONSTRAINT chk_alias_origen
        CHECK (origen IN ('manual', 'proveedor', 'catalogo')),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_alias_producto
        FOREIGN KEY (id_producto) REFERENCES productos(id)
        ON DELETE CASCADE,
    CONSTRAINT uq_alias_producto_termino UNIQUE (id_producto, termino)
);

CREATE INDEX idx_alias_termino_trgm
    ON producto_alias USING gin (termino gin_trgm_ops);

-- Tabla: tasa_cambio
-- Los catalogos mezclan precios en Bs. y en USD.
CREATE TABLE tasa_cambio (
    id SERIAL PRIMARY KEY,
    moneda CHAR(3) NOT NULL,
    tasa NUMERIC(14, 6) NOT NULL
        CONSTRAINT chk_tasa_positiva CHECK (tasa > 0),
    vigente_desde DATE NOT NULL DEFAULT CURRENT_DATE,
    CONSTRAINT uq_tasa_moneda_fecha UNIQUE (moneda, vigente_desde)
);

-- =====================================================================
-- Espejo DBISAM para ventas y catalogo (migracion 32.0)
-- =====================================================================
CREATE TABLE IF NOT EXISTS dbisam_venta (
    id_operacion        INTEGER NOT NULL,
    tipo                SMALLINT NOT NULL,
    documento           VARCHAR(40) NOT NULL DEFAULT '',
    estado              SMALLINT,
    visible             BOOLEAN NOT NULL DEFAULT FALSE,
    total_neto          NUMERIC(18, 6),
    factor_referencia   NUMERIC(18, 6),
    fecha_operacion     DATE,
    fecha_emision       DATE,
    hora_emision        TIME(3),
    emitida_en          TIMESTAMP,
    fecha_factura       DATE,
    deposito_origen     INTEGER,
    cliente             TEXT NOT NULL DEFAULT '',
    usuario             TEXT NOT NULL DEFAULT '',
    presente_origen     BOOLEAN NOT NULL DEFAULT TRUE,
    cargado_en          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_venta PRIMARY KEY (id_operacion, tipo)
);

COMMENT ON TABLE dbisam_venta IS
    'Espejo de SOperacionInv. La clave real es (id_operacion, tipo); el documento no es unico.';
COMMENT ON COLUMN dbisam_venta.fecha_operacion IS
    'Fecha de venta usada por los reportes: MIN(FDI_FECHAOPERACION) de las lineas vigentes. NULL si no hay lineas o si sus fechas difieren.';
COMMENT ON COLUMN dbisam_venta.fecha_emision IS
    'FTI_FECHAEMISION. No se usa como fecha de venta; suele ser un dia posterior a la operacion.';
COMMENT ON COLUMN dbisam_venta.emitida_en IS
    'fecha_emision + hora_emision en hora local de la ferreteria.';
COMMENT ON COLUMN dbisam_venta.cliente IS
    'FTI_PERSONACONTACTO (nombre o razon social del cliente en a2).';
COMMENT ON COLUMN dbisam_venta.usuario IS
    'Nombre de Susuarios.Nombre asociado a SOperacionInv.FTI_USER.';
COMMENT ON COLUMN dbisam_venta.presente_origen IS
    'FALSE solo despues de una reconciliacion completa y estable que no encontro la fila.';

CREATE TABLE IF NOT EXISTS dbisam_venta_linea (
    id_linea             BIGINT PRIMARY KEY,
    id_operacion         INTEGER NOT NULL,
    linea                SMALLINT,
    documento            VARCHAR(40) NOT NULL DEFAULT '',
    tipo_operacion       SMALLINT NOT NULL,
    estado               SMALLINT,
    visible              BOOLEAN NOT NULL DEFAULT FALSE,
    codigo               VARCHAR(64) NOT NULL DEFAULT '',
    cantidad             NUMERIC(18, 6),
    fecha_operacion      DATE,
    precio_con_descuento NUMERIC(18, 6),
    precio_sin_descuento NUMERIC(18, 6),
    costo_actual_ext     NUMERIC(18, 6),
    presente_origen      BOOLEAN NOT NULL DEFAULT TRUE,
    cargado_en           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_venta_linea IS
    'Espejo de SDetalleVenta. Se une a dbisam_venta por (id_operacion, tipo_operacion).';
COMMENT ON COLUMN dbisam_venta_linea.id_linea IS
    'FDI_AUTOINCREMENT. Clave estable para el upsert; no usar (operacion, linea) aunque hoy sea unico.';

CREATE TABLE IF NOT EXISTS dbisam_anulacion (
    id_operacion     INTEGER NOT NULL,
    tipo             SMALLINT NOT NULL,
    documento        VARCHAR(40),
    fecha_emision    DATE,
    presente_origen  BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_anulacion PRIMARY KEY (id_operacion, tipo)
);

COMMENT ON TABLE dbisam_anulacion IS
    'Espejo de Anulaciones/SOperacionInv. Puede contener referencias sin cabecera; se conservan.';

CREATE TABLE IF NOT EXISTS dbisam_producto (
    codigo            VARCHAR(64) PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    categoria_codigo  VARCHAR(64) NOT NULL DEFAULT '',
    marca             VARCHAR(64) NOT NULL DEFAULT '',
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_producto IS
    'Espejo de Sinventario. El estado es FI_STATUS; no se interpreta.';

CREATE TABLE IF NOT EXISTS dbisam_categoria (
    codigo            VARCHAR(64) PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_categoria IS
    'Espejo de Scategoria.';

CREATE TABLE IF NOT EXISTS dbisam_deposito (
    codigo            INTEGER PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_deposito IS
    'Espejo de Sdepositos.';

CREATE TABLE IF NOT EXISTS dbisam_existencia (
    codigo            VARCHAR(64) NOT NULL,
    deposito          INTEGER NOT NULL,
    lote              VARCHAR(128) NOT NULL DEFAULT '',
    existencia        NUMERIC(18, 6),
    tipo              SMALLINT,
    estado            SMALLINT,
    visible           BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_existencia PRIMARY KEY (codigo, deposito, lote)
);

COMMENT ON TABLE dbisam_existencia IS
    'Espejo de SinvDep por producto, deposito y lote. Lote vacio se guarda como cadena vacia porque la PK no admite NULL.';

CREATE TABLE IF NOT EXISTS dbisam_precio (
    codigo              VARCHAR(64) PRIMARY KEY,
    costo_actual_ext    NUMERIC(18, 6),
    p01_sin_impuesto    NUMERIC(18, 6),
    p01_total           NUMERIC(18, 6),
    p01_total_ext       NUMERIC(18, 6),
    iva_activo          BOOLEAN,
    iva_exento          BOOLEAN,
    iva_monto           NUMERIC(18, 6),
    presente_origen     BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_precio IS
    'Espejo de a2InvCostosPrecios. P01 se conserva en moneda nacional y extranjera; la normalizacion se hace al leer.';

CREATE TABLE IF NOT EXISTS dbisam_proveedor (
    codigo            VARCHAR(64) PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    telefono          TEXT NOT NULL DEFAULT '',
    email             TEXT NOT NULL DEFAULT '',
    contacto          TEXT NOT NULL DEFAULT '',
    rif               TEXT NOT NULL DEFAULT '',
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_proveedor IS
    'Espejo de Sproveedor.';

CREATE TABLE IF NOT EXISTS dbisam_producto_proveedor (
    codigo_producto   VARCHAR(64) NOT NULL,
    codigo_proveedor  VARCHAR(64) NOT NULL,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_producto_proveedor
        PRIMARY KEY (codigo_producto, codigo_proveedor)
);

COMMENT ON TABLE dbisam_producto_proveedor IS
    'Espejo de Sprovinvent. No se exige que el proveedor exista para conservar la relacion.';

CREATE TABLE IF NOT EXISTS dbisam_tasa (
    codigo            INTEGER PRIMARY KEY,
    descripcion       TEXT NOT NULL DEFAULT '',
    factor            NUMERIC(18, 6),
    estado            BOOLEAN,
    presente_origen   BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_tasa IS
    'Espejo de Smoneda. La lectura busca Dolares y exige factor > 0; no fija un valor.';

CREATE TABLE IF NOT EXISTS dbisam_compra_linea (
    id_linea             BIGINT PRIMARY KEY,
    id_operacion         INTEGER NOT NULL,
    linea                SMALLINT,
    documento            VARCHAR(40) NOT NULL DEFAULT '',
    tipo_operacion       SMALLINT NOT NULL,
    estado               SMALLINT,
    visible              BOOLEAN NOT NULL DEFAULT FALSE,
    codigo               VARCHAR(64) NOT NULL DEFAULT '',
    cantidad             NUMERIC(18, 6),
    fecha_operacion      DATE,
    precio_con_descuento NUMERIC(18, 6),
    precio_sin_descuento NUMERIC(18, 6),
    costo_actual_ext     NUMERIC(18, 6),
    codigo_proveedor     VARCHAR(64) NOT NULL DEFAULT '',
    presente_origen      BOOLEAN NOT NULL DEFAULT TRUE,
    cargado_en           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_compra_linea IS
    'Espejo de SDetalleCompra. Se crea en la fase 1 y se llena en la fase 3.';

CREATE TABLE IF NOT EXISTS dbisam_sync_estado (
    tabla                 TEXT PRIMARY KEY,
    marca_agua            TIMESTAMP,
    ultima_carga          TIMESTAMPTZ,
    ultima_reconciliacion TIMESTAMPTZ,
    ultimo_modo           TEXT,
    ultimo_resultado      TEXT,
    filas_leidas          BIGINT,
    filas_escritas        BIGINT,
    filas_incidencia      BIGINT,
    duracion_ms           INTEGER,
    mensaje               TEXT,
    actualizado_en        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_sync_estado IS
    'Una fila por conjunto sincronizado. La marca de agua es local y solo avanza si la lectura fue estable.';

CREATE TABLE IF NOT EXISTS dbisam_sync_ejecucion (
    id_ejecucion      BIGSERIAL PRIMARY KEY,
    inicio            TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fin               TIMESTAMPTZ,
    modo              TEXT NOT NULL,
    tabla             TEXT,
    desde             TIMESTAMP,
    hasta             TIMESTAMP,
    filas_leidas      BIGINT NOT NULL DEFAULT 0,
    filas_escritas    BIGINT NOT NULL DEFAULT 0,
    filas_incidencia  BIGINT NOT NULL DEFAULT 0,
    resultado         TEXT NOT NULL DEFAULT 'en_curso',
    mensaje           TEXT,
    duracion_ms       INTEGER,
    CONSTRAINT chk_dbisam_sync_ejecucion_resultado
        CHECK (resultado IN ('en_curso', 'ok', 'parcial', 'error', 'no_disponible'))
);

CREATE TABLE IF NOT EXISTS dbisam_sync_incidencia (
    id_incidencia   BIGSERIAL PRIMARY KEY,
    id_ejecucion    BIGINT REFERENCES dbisam_sync_ejecucion(id_ejecucion)
                    ON DELETE CASCADE,
    tabla           TEXT NOT NULL,
    clave           TEXT,
    motivo          TEXT NOT NULL,
    datos           JSONB,
    detectada_en    TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_sync_incidencia IS
    'Filas invalidas o incoherentes. No se corrigen a ciegas; se conservan 90 dias por defecto.';

CREATE INDEX IF NOT EXISTS idx_dbisam_venta_fecha
    ON dbisam_venta (fecha_operacion, tipo, estado)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_emision
    ON dbisam_venta (emitida_en)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_filtros
    ON dbisam_venta (tipo, estado, visible)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_linea_fecha
    ON dbisam_venta_linea (fecha_operacion, tipo_operacion, estado)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_linea_operacion
    ON dbisam_venta_linea (id_operacion, tipo_operacion);
CREATE INDEX IF NOT EXISTS idx_dbisam_venta_linea_codigo
    ON dbisam_venta_linea (codigo);
CREATE INDEX IF NOT EXISTS idx_dbisam_anulacion_tipo
    ON dbisam_anulacion (tipo);
CREATE INDEX IF NOT EXISTS idx_dbisam_anulacion_tipo_documento
    ON dbisam_anulacion (tipo, documento, fecha_emision)
    WHERE documento IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_dbisam_existencia_codigo
    ON dbisam_existencia (codigo);
CREATE INDEX IF NOT EXISTS idx_dbisam_producto_categoria
    ON dbisam_producto (categoria_codigo);
CREATE INDEX IF NOT EXISTS idx_dbisam_compra_linea_fecha
    ON dbisam_compra_linea (fecha_operacion, tipo_operacion, estado)
    WHERE presente_origen;
CREATE INDEX IF NOT EXISTS idx_dbisam_sync_incidencia_tabla
    ON dbisam_sync_incidencia (tabla, detectada_en DESC);
CREATE INDEX IF NOT EXISTS idx_dbisam_sync_incidencia_detectada
    ON dbisam_sync_incidencia (detectada_en);
CREATE INDEX IF NOT EXISTS idx_dbisam_sync_ejecucion_inicio
    ON dbisam_sync_ejecucion (inicio DESC);

-- Permisos del rol de aplicacion en esta base: solo datos, nunca estructura.
GRANT CONNECT ON DATABASE ferreteria_rag TO app_ferreteria;
GRANT USAGE ON SCHEMA public TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON archivos_subidos, proveedores, categoria, productos,
       producto_proveedor, historial_precios, compras, detalle_compra,
       evaluacion_proveedor, stock_movimientos, producto_alias, tasa_cambio,
       dbisam_venta, dbisam_venta_linea, dbisam_anulacion, dbisam_producto,
       dbisam_categoria, dbisam_deposito, dbisam_existencia, dbisam_precio,
       dbisam_proveedor, dbisam_producto_proveedor, dbisam_tasa,
       dbisam_compra_linea, dbisam_sync_estado, dbisam_sync_ejecucion,
       dbisam_sync_incidencia
    TO app_ferreteria;
-- La configuracion de stock se lee y se actualiza, pero no se borra.
GRANT SELECT, INSERT, UPDATE ON configuracion_stock TO app_ferreteria;
GRANT USAGE, SELECT ON SEQUENCE
    dbisam_sync_ejecucion_id_ejecucion_seq,
    dbisam_sync_incidencia_id_incidencia_seq
    TO app_ferreteria;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_ferreteria;

COMMENT ON DATABASE ferreteria_rag IS
    'Catalogo de productos, proveedores y categorias del sistema RAG';
COMMENT ON TABLE producto_proveedor IS
    'Oferta de un proveedor para un producto: precio, plazo y disponibilidad';
COMMENT ON TABLE historial_precios IS
    'Precio de cada oferta en el tiempo, para comparar y ver tendencias';
COMMENT ON TABLE compras IS
    'Ordenes de compra recibidas: base objetiva de cumplimiento y puntualidad';
COMMENT ON TABLE stock_movimientos IS
    'Entradas, salidas y ajustes: base del consumo y de las alertas de stock';
COMMENT ON COLUMN productos.punto_reorden IS
    'Umbral propio del producto; si es NULL se usa configuracion_stock';
COMMENT ON COLUMN archivos_subidos.observacion_comercial IS
    'Nota comercial compartida por los productos asociados al catalogo.';
COMMENT ON COLUMN productos.observacion_comercial IS
    'Nota comercial particular del producto.';
COMMENT ON COLUMN productos.descripcion_vectorial IS
    'Embedding de 384 dimensiones de intfloat/multilingual-e5-small';
COMMENT ON COLUMN productos.origen_ubicacion IS
    'Ubicacion de la ficha dentro del catalogo original: pagina en PDF y hoja/fila en XLSX; NULL si no se puede posicionar.';


-- =====================================================================
-- 3. BASE DE DATOS DE USUARIOS: ferreteria_usuarios
--    Autenticacion, roles y bitacora inmutable de auditoria.
-- =====================================================================

\connect ferreteria_usuarios

-- Tabla: rol (RF-01.2)
CREATE TABLE rol (
    id_rol SERIAL PRIMARY KEY,
    nombre VARCHAR(50) NOT NULL UNIQUE,
    descripcion TEXT,
    protegido BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE UNIQUE INDEX uq_rol_nombre_lower ON rol (LOWER(nombre));

-- Capacidades cerradas que pueden asignarse a roles no administrativos.
CREATE TABLE permiso (
    id_permiso SERIAL PRIMARY KEY,
    clave VARCHAR(80) NOT NULL UNIQUE,
    nombre VARCHAR(100) NOT NULL,
    descripcion TEXT NOT NULL,
    orden SMALLINT NOT NULL DEFAULT 0
);

INSERT INTO permiso (clave, nombre, descripcion, orden) VALUES
    ('usuarios:gestionar', 'Gestionar usuarios', 'Consultar y administrar cuentas del sistema.', 10),
    ('catalogos:ingestar', 'Cargar catalogos', 'Cargar catalogos de productos y consultar su procesamiento.', 20),
    ('catalogos:eliminar', 'Eliminar catalogos', 'Eliminar catalogos y los productos que contienen.', 30),
    ('configuracion:diagnostico', 'Consultar diagnostico', 'Consultar estado de bases de datos y limites tecnicos.', 40),
    ('bitacora:consultar', 'Consultar bitacora', 'Consultar el historial de auditoria del sistema.', 50),
    ('consultar_historial_busquedas_global', 'Consultar historial global de busquedas', 'Consultar las busquedas realizadas por cualquier cuenta del sistema.', 60),
    ('estadisticas:ventas:consultar', 'Consultar estadisticas de ventas', 'Consultar totales, tendencias y rankings del historial de ventas.', 70),
    ('chat:consultar', 'Consultar chatbot', 'Usar el asistente de chat comercial para consultar catalogo, ventas e inventario.', 80)
ON CONFLICT (clave) DO UPDATE SET
    nombre = EXCLUDED.nombre,
    descripcion = EXCLUDED.descripcion,
    orden = EXCLUDED.orden;

CREATE TABLE rol_permiso (
    id_rol INT NOT NULL,
    id_permiso INT NOT NULL,
    PRIMARY KEY (id_rol, id_permiso),
    CONSTRAINT fk_rol_permiso_rol
        FOREIGN KEY (id_rol) REFERENCES rol(id_rol) ON DELETE CASCADE,
    CONSTRAINT fk_rol_permiso_permiso
        FOREIGN KEY (id_permiso) REFERENCES permiso(id_permiso) ON DELETE RESTRICT
);

-- Semilla inicial: el rol admin siempre es de sistema y ventas conserva el
-- acceso de consulta que tenia antes de introducir permisos configurables.
INSERT INTO rol (nombre, descripcion, protegido) VALUES
    ('admin', 'Acceso total a las funciones administrativas del sistema', TRUE),
    ('ventas', 'Consulta de productos, chat RAG y disponibilidad', FALSE)
ON CONFLICT (nombre) DO NOTHING;

INSERT INTO rol_permiso (id_rol, id_permiso)
SELECT r.id_rol, p.id_permiso
  FROM rol r
 CROSS JOIN permiso p
 WHERE LOWER(r.nombre) = 'admin'
ON CONFLICT (id_rol, id_permiso) DO NOTHING;

-- Tabla: usuarios
CREATE TABLE usuarios (
    id SERIAL PRIMARY KEY,
    id_rol INT NOT NULL,
    cedula VARCHAR(20) NOT NULL UNIQUE,
    nombre VARCHAR(100) NOT NULL,
    apellido VARCHAR(100) NOT NULL,
    usuario VARCHAR(50) NOT NULL UNIQUE,
    password VARCHAR(255) NOT NULL,
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    -- TRUE cuando un administrador entrego una clave temporal: la persona
    -- debe cambiarla antes de seguir usando el sistema (migracion 15.0).
    debe_cambiar_clave BOOLEAN NOT NULL DEFAULT FALSE,
    -- Version de sesion: los JWT llevan este valor y dejan de servir cuando
    -- sube (cambio de clave, restablecimiento o cierre de todas las sesiones).
    token_version INTEGER NOT NULL DEFAULT 0,
    imagen_perfil BYTEA,

    CONSTRAINT fk_usuarios_rol
        FOREIGN KEY (id_rol) REFERENCES rol(id_rol)
        ON DELETE RESTRICT,
    CONSTRAINT chk_usuarios_imagen_perfil_tamano
        CHECK (imagen_perfil IS NULL OR octet_length(imagen_perfil) <= 2097152)
);

CREATE UNIQUE INDEX uq_usuarios_usuario_lower ON usuarios (LOWER(usuario));
CREATE UNIQUE INDEX uq_usuarios_cedula_lower ON usuarios (LOWER(cedula));

-- Acceso confidencial a la categoría Administrativa: solo concesiones por
-- cuenta; nunca se hereda de rol_permiso.
CREATE TABLE acceso_administrativo_usuario (
    id_usuario INT PRIMARY KEY,
    concedido_por INT NOT NULL,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_acceso_administrativo_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id) ON DELETE CASCADE,
    CONSTRAINT fk_acceso_administrativo_concedido_por
        FOREIGN KEY (concedido_por) REFERENCES usuarios(id) ON DELETE RESTRICT,
    CONSTRAINT chk_acceso_administrativo_sin_autoconcesion
        CHECK (id_usuario <> concedido_por)
);

-- Preferencia personal del período inicial de estadísticas de ventas.
CREATE TABLE preferencias_estadisticas_ventas (
    id_usuario INT PRIMARY KEY,
    periodo VARCHAR(20) NOT NULL DEFAULT 'mes_actual'
        CHECK (periodo IN ('mes_actual', 'personalizado')),
    fecha_desde DATE,
    fecha_hasta DATE,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_preferencia_ventas_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id) ON DELETE CASCADE,
    CONSTRAINT chk_preferencia_ventas_rango
        CHECK (
            (periodo = 'mes_actual'
                AND fecha_desde IS NULL AND fecha_hasta IS NULL)
            OR
            (periodo = 'personalizado'
                AND fecha_desde IS NOT NULL AND fecha_hasta IS NOT NULL
                AND fecha_desde <= fecha_hasta
                AND fecha_hasta - fecha_desde <= 3660)
        )
);

-- Notificaciones de seguridad en la aplicacion. Cada administrador tiene
-- estado de lectura propio; las alertas no sustituyen la bitacora inmutable.
CREATE TABLE notificaciones_seguridad (
    id_notificacion BIGSERIAL PRIMARY KEY,
    id_destinatario INTEGER NOT NULL,
    tipo VARCHAR(50) NOT NULL,
    titulo VARCHAR(160) NOT NULL,
    resumen VARCHAR(500) NOT NULL,
    detalle JSONB NOT NULL DEFAULT '{}'::jsonb,
    creada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    leida_en TIMESTAMPTZ,

    CONSTRAINT fk_notificaciones_destinatario
        FOREIGN KEY (id_destinatario) REFERENCES usuarios(id)
        ON DELETE CASCADE
);

CREATE INDEX idx_notificaciones_destinatario_fecha
    ON notificaciones_seguridad (id_destinatario, creada_en DESC, id_notificacion DESC);

CREATE INDEX idx_notificaciones_pendientes
    ON notificaciones_seguridad (id_destinatario, creada_en DESC)
    WHERE leida_en IS NULL;

-- Preferencias compartidas y bandeja separada de sugerencias de reposición.
CREATE TABLE configuracion_alertas_reposicion (
    id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    periodo_ventas VARCHAR(12) NOT NULL DEFAULT 'mensual'
        CHECK (periodo_ventas IN ('diario', 'semanal', 'mensual', 'anual')),
    dias_cobertura SMALLINT NOT NULL DEFAULT 14
        CHECK (dias_cobertura BETWEEN 1 AND 365),
    frecuencia VARCHAR(12) NOT NULL DEFAULT 'diaria_1'
        CHECK (frecuencia IN ('diaria_1', 'diaria_2', 'diaria_3', 'semanal', 'mensual')),
    deposito_codigo INTEGER,
    habilitada BOOLEAN NOT NULL DEFAULT FALSE,
    ultimo_slot_ejecutado VARCHAR(80),
    actualizado_por INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO configuracion_alertas_reposicion (id) VALUES (1);

CREATE TABLE estado_alertas_reposicion (
    codigo_producto VARCHAR(40) NOT NULL,
    deposito_codigo INTEGER NOT NULL,
    activa BOOLEAN NOT NULL DEFAULT TRUE,
    ultimo_slot_notificado VARCHAR(80),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (codigo_producto, deposito_codigo)
);

CREATE TABLE notificaciones_reposicion (
    id_notificacion BIGSERIAL PRIMARY KEY,
    id_destinatario INTEGER NOT NULL
        REFERENCES usuarios(id) ON DELETE CASCADE,
    slot_ejecucion VARCHAR(80) NOT NULL,
    titulo VARCHAR(160) NOT NULL,
    resumen VARCHAR(500) NOT NULL,
    detalle JSONB NOT NULL DEFAULT '{}'::jsonb,
    creada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    leida_en TIMESTAMPTZ,
    CONSTRAINT uq_notificacion_reposicion_destinatario_slot
        UNIQUE (id_destinatario, slot_ejecucion)
);

CREATE INDEX idx_notificaciones_reposicion_destinatario_id
    ON notificaciones_reposicion
       (id_destinatario, id_notificacion DESC);
CREATE INDEX idx_notificaciones_reposicion_pendientes
    ON notificaciones_reposicion (id_destinatario)
    WHERE leida_en IS NULL;

-- Historial privado de busquedas recientes, hasta 50 terminos por usuario.
CREATE TABLE historial_busquedas (
    id_historial BIGSERIAL PRIMARY KEY,
    id_usuario INT NOT NULL,
    consulta VARCHAR(200) NOT NULL CHECK (length(trim(consulta)) > 0),
    consulta_normalizada TEXT NOT NULL
        CHECK (length(trim(consulta_normalizada)) > 0),
    consultada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_historial_busquedas_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id)
        ON DELETE CASCADE,
    CONSTRAINT uq_historial_busquedas_usuario_consulta
        UNIQUE (id_usuario, consulta_normalizada)
);

CREATE INDEX idx_historial_busquedas_recientes
    ON historial_busquedas (id_usuario, consultada_en DESC, id_historial DESC);

-- Conversaciones privadas del asistente comercial. Solo pertenecen a su cuenta.
CREATE TABLE chat_conversaciones (
    id_conversacion BIGSERIAL PRIMARY KEY,
    id_usuario INT NOT NULL,
    titulo VARCHAR(120) NOT NULL CHECK (length(trim(titulo)) > 0),
    creada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_chat_conversaciones_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id)
        ON DELETE CASCADE
);

CREATE INDEX idx_chat_conversaciones_usuario
    ON chat_conversaciones (id_usuario, actualizada_en DESC, id_conversacion DESC);

CREATE TABLE chat_mensajes (
    id_mensaje BIGSERIAL PRIMARY KEY,
    id_conversacion BIGINT NOT NULL,
    rol VARCHAR(20) NOT NULL CHECK (rol IN ('usuario', 'asistente', 'sistema')),
    contenido VARCHAR(5000) NOT NULL CHECK (length(trim(contenido)) > 0),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    exportacion_disponible BOOLEAN NOT NULL DEFAULT FALSE,
    modo_administrativo BOOLEAN NOT NULL DEFAULT FALSE,

    CONSTRAINT fk_chat_mensajes_conversacion
        FOREIGN KEY (id_conversacion) REFERENCES chat_conversaciones(id_conversacion)
        ON DELETE CASCADE
);

CREATE INDEX idx_chat_mensajes_conversacion
    ON chat_mensajes (id_conversacion, creado_en ASC, id_mensaje ASC);

-- Historial central de busquedas: cada busqueda real queda registrada para
-- que las cuentas autorizadas consulten las de cualquier usuario. No tiene el
-- limite de 50 terminos del historial privado y no se borra con el.
CREATE TABLE bitacora_busquedas (
    id_evento BIGSERIAL PRIMARY KEY,
    id_usuario INT NOT NULL,
    consulta VARCHAR(200) NOT NULL CHECK (length(trim(consulta)) > 0),
    consultada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_bitacora_busquedas_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id)
        ON DELETE RESTRICT
);

CREATE INDEX idx_bitacora_busquedas_fecha
    ON bitacora_busquedas (consultada_en DESC, id_evento DESC);

CREATE INDEX idx_bitacora_busquedas_usuario
    ON bitacora_busquedas (id_usuario, consultada_en DESC, id_evento DESC);

-- Tabla: bitacora (RF-05)
-- id_usuario admite NULL para poder auditar intentos de login fallidos
-- con un usuario inexistente. Es inmutable: no se permite UPDATE/DELETE.
CREATE TABLE bitacora (
    id_bitacora SERIAL PRIMARY KEY,
    id_usuario INT,
    fecha DATE NOT NULL DEFAULT CURRENT_DATE,
    hora TIME NOT NULL DEFAULT CURRENT_TIME,
    accion TEXT NOT NULL CHECK (length(trim(accion)) > 0),
    ip VARCHAR(45),
    modulo VARCHAR(50),
    -- Estado anterior y posterior de las operaciones sensibles. La aplicacion
    -- elimina cualquier clave relacionada con secretos antes de insertar.
    detalle JSONB,

    CONSTRAINT fk_bitacora_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id)
        ON DELETE RESTRICT
);

-- Filtros del visor de auditoria (RF-05.2).
CREATE INDEX idx_bitacora_fecha ON bitacora (fecha);
CREATE INDEX idx_bitacora_usuario ON bitacora (id_usuario);
CREATE INDEX idx_bitacora_modulo ON bitacora (modulo);

COMMENT ON COLUMN bitacora.detalle IS
    'Metadatos estructurados del evento auditado; nunca contiene contrasenas, hashes ni tokens.';

-- Funcion que garantiza la inmutabilidad de la bitacora.
CREATE OR REPLACE FUNCTION fn_bitacora_inmutable()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'La bitacora es inmutable: operacion % no permitida', TG_OP;
END;
$$;

CREATE TRIGGER trg_bitacora_inmutable
    BEFORE UPDATE OR DELETE ON bitacora
    FOR EACH ROW EXECUTE FUNCTION fn_bitacora_inmutable();

-- TRUNCATE no dispara triggers de fila: se bloquea a nivel de sentencia.
CREATE TRIGGER trg_bitacora_no_truncate
    BEFORE TRUNCATE ON bitacora
    FOR EACH STATEMENT EXECUTE FUNCTION fn_bitacora_inmutable();

COMMENT ON DATABASE ferreteria_usuarios IS
    'Usuarios, roles y bitacora de auditoria del sistema';

-- =====================================================================
-- 4. PERMISOS DEL ROL DE APLICACION EN ferreteria_usuarios
--    La bitacora solo admite INSERT y SELECT: ni UPDATE ni DELETE,
--    ni siquiera para el usuario con el que corre la API.
-- =====================================================================

GRANT CONNECT ON DATABASE ferreteria_usuarios TO app_ferreteria;
GRANT USAGE ON SCHEMA public TO app_ferreteria;

-- El catalogo de capacidades es de solo lectura para la API. Los roles y su
-- relacion con las capacidades se administran por endpoints autorizados.
GRANT SELECT ON permiso TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE ON rol TO app_ferreteria;
GRANT SELECT, INSERT, DELETE ON rol_permiso TO app_ferreteria;

-- Usuarios: alta y modificacion. Sin DELETE: las cuentas se desactivan
-- (activo = FALSE) para conservar la trazabilidad de la auditoria.
GRANT SELECT, INSERT, UPDATE ON usuarios TO app_ferreteria;
GRANT SELECT, INSERT, DELETE
    ON acceso_administrativo_usuario TO app_ferreteria;

-- Preferencias personales del período inicial de estadísticas de ventas.
GRANT SELECT, INSERT, UPDATE ON preferencias_estadisticas_ventas TO app_ferreteria;

-- Notificaciones: el usuario puede crear, consultar, marcar y depurar
-- exclusivamente la bandeja de notificaciones de seguridad.
GRANT SELECT, INSERT, UPDATE, DELETE ON notificaciones_seguridad TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON configuracion_alertas_reposicion TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON estado_alertas_reposicion TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON notificaciones_reposicion TO app_ferreteria;
GRANT USAGE, SELECT
    ON SEQUENCE notificaciones_reposicion_id_notificacion_seq TO app_ferreteria;

-- Historial privado: permite consultar, actualizar, recortar y borrar las
-- busquedas de la propia cuenta desde la aplicacion.
GRANT SELECT, INSERT, UPDATE, DELETE ON historial_busquedas TO app_ferreteria;

-- Conversaciones del chat: aisladas por usuario y limitadas por la API.
GRANT SELECT, INSERT, UPDATE, DELETE ON chat_conversaciones TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE ON chat_mensajes TO app_ferreteria;
GRANT USAGE, SELECT ON SEQUENCE chat_conversaciones_id_conversacion_seq TO app_ferreteria;
GRANT USAGE, SELECT ON SEQUENCE chat_mensajes_id_mensaje_seq TO app_ferreteria;

-- Historial central: solo insercion y consulta. La aplicacion no lo modifica
-- ni lo borra; el visor es de solo lectura.
GRANT SELECT, INSERT ON bitacora_busquedas TO app_ferreteria;

-- Bitacora: solo insercion y consulta. La inmutabilidad se garantiza en
-- dos capas: permisos y trigger.
GRANT SELECT, INSERT ON bitacora TO app_ferreteria;

GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_ferreteria;
