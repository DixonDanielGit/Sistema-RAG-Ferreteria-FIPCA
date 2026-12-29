-- =====================================================================
-- Migracion 42.0 - Control y cancelacion de la sincronizacion DBISAM
--
-- Registra el proceso del ETL y el backend de PostgreSQL de una ejecucion
-- para poder cancelarla o interrumpirla por timeout, liberando el lock
-- advisory aunque el proceso este bloqueado leyendo la fuente DBISAM.
-- =====================================================================

ALTER TABLE dbisam_sync_ejecucion
    ADD COLUMN IF NOT EXISTS pid INTEGER,
    ADD COLUMN IF NOT EXISTS backend_pid INTEGER;

COMMENT ON COLUMN dbisam_sync_ejecucion.pid IS
    'PID del proceso del ETL que ejecuta esta sincronizacion (solo lectura de A2).';

COMMENT ON COLUMN dbisam_sync_ejecucion.backend_pid IS
    'PID del backend de PostgreSQL que mantiene el lock advisory de la ejecucion.';

ALTER TABLE dbisam_sync_ejecucion
    DROP CONSTRAINT IF EXISTS chk_dbisam_sync_ejecucion_resultado;

ALTER TABLE dbisam_sync_ejecucion
    ADD CONSTRAINT chk_dbisam_sync_ejecucion_resultado
    CHECK (resultado IN ('en_curso', 'ok', 'parcial', 'error', 'no_disponible', 'cancelada'));
