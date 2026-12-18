DROP INDEX IF EXISTS idx_dbisam_anulacion_tipo_documento;

ALTER TABLE dbisam_anulacion
    DROP COLUMN IF EXISTS fecha_emision,
    DROP COLUMN IF EXISTS documento;
