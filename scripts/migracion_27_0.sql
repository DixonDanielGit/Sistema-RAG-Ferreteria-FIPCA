-- Migracion 27.0 - Alertas configurables de reposicion
--
-- Aplicar sobre ferreteria_usuarios:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 27_0

CREATE TABLE IF NOT EXISTS configuracion_alertas_reposicion (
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

INSERT INTO configuracion_alertas_reposicion (id)
VALUES (1)
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS estado_alertas_reposicion (
    codigo_producto VARCHAR(40) NOT NULL,
    deposito_codigo INTEGER NOT NULL,
    activa BOOLEAN NOT NULL DEFAULT TRUE,
    ultimo_slot_notificado VARCHAR(80),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (codigo_producto, deposito_codigo)
);

CREATE TABLE IF NOT EXISTS notificaciones_reposicion (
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

-- Permite actualizar instalaciones que ya crearon la tabla sin esta columna.
ALTER TABLE notificaciones_reposicion
    ADD COLUMN IF NOT EXISTS leida_en TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_notificaciones_reposicion_pendientes
    ON notificaciones_reposicion (id_destinatario)
    WHERE leida_en IS NULL;

CREATE INDEX IF NOT EXISTS idx_notificaciones_reposicion_destinatario_id
    ON notificaciones_reposicion
       (id_destinatario, id_notificacion DESC);

GRANT SELECT, INSERT, UPDATE, DELETE
    ON configuracion_alertas_reposicion TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON estado_alertas_reposicion TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON notificaciones_reposicion TO app_ferreteria;
GRANT USAGE, SELECT
    ON SEQUENCE notificaciones_reposicion_id_notificacion_seq TO app_ferreteria;

COMMENT ON TABLE configuracion_alertas_reposicion IS
    'Configuración compartida de sugerencias de reposición';
COMMENT ON TABLE estado_alertas_reposicion IS
    'Estado por producto y depósito para deduplicar episodios de reposición';
COMMENT ON TABLE notificaciones_reposicion IS
    'Bandeja de sugerencias de reposición, independiente de las alertas de seguridad';
