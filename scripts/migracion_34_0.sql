-- =====================================================================
-- Migracion 34.0 - Documento en dbisam_anulacion para cruzar anulaciones
--
-- Anulaciones/SOperacionInv.dat usa su propio FTI_AUTOINCREMENT distinto
-- al de SOperacionInv.dat; el cruce real con dbisam_venta es (documento, tipo).
-- =====================================================================

ALTER TABLE dbisam_anulacion
    ADD COLUMN IF NOT EXISTS documento VARCHAR(40),
    ADD COLUMN IF NOT EXISTS fecha_emision DATE;

COMMENT ON COLUMN dbisam_anulacion.documento IS
    'FTI_DOCUMENTO de la operacion anulada; enlaza Anulaciones/SOperacionInv con dbisam_venta.';

COMMENT ON COLUMN dbisam_anulacion.fecha_emision IS
    'FTI_FECHAEMISION de la operacion anulada; evita colisiones si un numero de documento se repite entre anos.';

DROP INDEX IF EXISTS idx_dbisam_anulacion_tipo_documento;
CREATE INDEX IF NOT EXISTS idx_dbisam_anulacion_tipo_documento
    ON dbisam_anulacion (tipo, documento, fecha_emision)
    WHERE documento IS NOT NULL;
