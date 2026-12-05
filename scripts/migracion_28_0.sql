-- Migracion 28.0 - Estado de completado y posposicion de notificaciones
--
-- Aplicar sobre ferreteria_usuarios despues de 27_0:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 28_0

ALTER TABLE notificaciones_seguridad
    ADD COLUMN IF NOT EXISTS completada_en TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS pospuesta_hasta TIMESTAMPTZ;

ALTER TABLE notificaciones_reposicion
    ADD COLUMN IF NOT EXISTS completada_en TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS pospuesta_hasta TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_notificaciones_seguridad_pospuestas
    ON notificaciones_seguridad (id_destinatario, pospuesta_hasta)
    WHERE completada_en IS NULL AND pospuesta_hasta IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_notificaciones_seguridad_completadas
    ON notificaciones_seguridad (id_destinatario, completada_en DESC)
    WHERE completada_en IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_notificaciones_reposicion_pospuestas
    ON notificaciones_reposicion (id_destinatario, pospuesta_hasta)
    WHERE completada_en IS NULL AND pospuesta_hasta IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_notificaciones_reposicion_completadas
    ON notificaciones_reposicion (id_destinatario, completada_en DESC)
    WHERE completada_en IS NOT NULL;
