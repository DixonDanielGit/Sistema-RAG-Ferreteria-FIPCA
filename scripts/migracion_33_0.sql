-- =====================================================================
-- Migracion 33.0 - Marcas persistidas de tablas DBISAM sincronizadas
--
-- Agrega el seguimiento de marcas de archivo de solo lectura usadas para
-- omitir conjuntos sin cambios. No escribe ni modifica DBISAM/Dbsys.
-- =====================================================================

ALTER TABLE dbisam_sync_estado
    ADD COLUMN IF NOT EXISTS marcas_fuente JSONB NOT NULL DEFAULT '{}'::jsonb;

COMMENT ON COLUMN dbisam_sync_estado.marcas_fuente IS
    'Marcas de archivos DBISAM verificadas tras una carga estable; solo PostgreSQL las conserva.';
