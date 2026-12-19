-- =====================================================================
-- Migracion 41.0 - Usuario de A2 en el espejo de ventas
--
-- Agrega el usuario que registró cada venta y fuerza una lectura completa
-- en la siguiente sincronizacion para poblar el historico.
-- =====================================================================

ALTER TABLE dbisam_venta
    ADD COLUMN IF NOT EXISTS usuario TEXT NOT NULL DEFAULT '';

COMMENT ON COLUMN dbisam_venta.usuario IS
    'Nombre de Susuarios.Nombre asociado a SOperacionInv.FTI_USER.';

UPDATE dbisam_sync_estado
   SET marca_agua = NULL,
       marcas_fuente = '{}'::jsonb,
       actualizado_en = CURRENT_TIMESTAMP
 WHERE tabla = 'ventas';
