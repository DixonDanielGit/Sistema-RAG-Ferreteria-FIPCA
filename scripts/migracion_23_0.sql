-- Migracion 23.0 - Elimina el correo de las cuentas de usuario
--
-- Las cuentas locales se identifican solo por su nombre de usuario. La
-- recuperacion queda a cargo del administrador mediante claves temporales.
-- Los campos de contacto de proveedores no se modifican.

DROP TABLE IF EXISTS tokens_recuperacion;
DROP INDEX IF EXISTS uq_usuarios_correo_lower;
ALTER TABLE usuarios DROP COLUMN IF EXISTS correo;
