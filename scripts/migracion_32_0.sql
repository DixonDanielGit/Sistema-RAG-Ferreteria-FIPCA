-- =====================================================================
-- Migracion 32.0 - Espejo DBISAM para ventas y catalogo
--
-- Crea las tablas de aterrizaje del ETL que lee los archivos DBISAM de A2
-- en modo solo lectura. No modifica A2 ni las tablas del sistema.
--
-- Se ejecuta en ferreteria_rag, conserva todos los datos y puede repetirse
-- de forma segura.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0
--
-- Baja (destructiva, hacer respaldo antes):
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0 --baja --confirmar
-- =====================================================================

-- ---------------------------------------------------------------------
-- Ventas: cabeceras
-- ---------------------------------------------------------------------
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
COMMENT ON COLUMN dbisam_venta.presente_origen IS
    'FALSE solo despues de una reconciliacion completa y estable que no encontro la fila.';

-- ---------------------------------------------------------------------
-- Ventas: lineas
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- Anulaciones
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dbisam_anulacion (
    id_operacion     INTEGER NOT NULL,
    tipo             SMALLINT NOT NULL,
    presente_origen  BOOLEAN NOT NULL DEFAULT TRUE,
    actualizado_en   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_dbisam_anulacion PRIMARY KEY (id_operacion, tipo)
);

COMMENT ON TABLE dbisam_anulacion IS
    'Espejo de Anulaciones/SOperacionInv. Puede contener referencias sin cabecera; se conservan.';

-- ---------------------------------------------------------------------
-- Catalogo
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- Existencias
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- Precios
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- Proveedores
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- Tasas
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- Compras (fase 3)
-- ---------------------------------------------------------------------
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
    presente_origen      BOOLEAN NOT NULL DEFAULT TRUE,
    cargado_en           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado_en       TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

COMMENT ON TABLE dbisam_compra_linea IS
    'Espejo de SDetalleCompra. Se crea en la fase 1 y se llena en la fase 3.';

-- ---------------------------------------------------------------------
-- Control de sincronizacion
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- Indices
-- ---------------------------------------------------------------------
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

-- ---------------------------------------------------------------------
-- Permisos del rol de aplicacion
-- ---------------------------------------------------------------------
GRANT SELECT, INSERT, UPDATE, DELETE ON
    dbisam_venta,
    dbisam_venta_linea,
    dbisam_anulacion,
    dbisam_producto,
    dbisam_categoria,
    dbisam_deposito,
    dbisam_existencia,
    dbisam_precio,
    dbisam_proveedor,
    dbisam_producto_proveedor,
    dbisam_tasa,
    dbisam_compra_linea,
    dbisam_sync_estado,
    dbisam_sync_ejecucion,
    dbisam_sync_incidencia
TO app_ferreteria;

GRANT USAGE, SELECT ON SEQUENCE
    dbisam_sync_ejecucion_id_ejecucion_seq,
    dbisam_sync_incidencia_id_incidencia_seq
TO app_ferreteria;
