-- =====================================================================
-- Migracion 19.0 - Notificaciones persistentes de seguridad
--
-- Las notificaciones son una bandeja por administrador; no sustituyen ni
-- modifican la bitacora inmutable. Se ejecuta en ferreteria_usuarios.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 19_0
-- =====================================================================

CREATE TABLE IF NOT EXISTS notificaciones_seguridad (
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

CREATE INDEX IF NOT EXISTS idx_notificaciones_destinatario_fecha
    ON notificaciones_seguridad (id_destinatario, creada_en DESC, id_notificacion DESC);

CREATE INDEX IF NOT EXISTS idx_notificaciones_pendientes
    ON notificaciones_seguridad (id_destinatario, creada_en DESC)
    WHERE leida_en IS NULL;

GRANT SELECT, INSERT, UPDATE, DELETE
    ON notificaciones_seguridad TO app_ferreteria;
GRANT USAGE, SELECT
    ON SEQUENCE notificaciones_seguridad_id_notificacion_seq TO app_ferreteria;
