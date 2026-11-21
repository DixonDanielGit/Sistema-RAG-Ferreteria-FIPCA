-- =====================================================================
-- Migracion 18.0 - Revocacion de sesiones (token_version)
--
-- Cada JWT lleva la version de sesion de la cuenta. Al cambiar la clave, al
-- restablecerla desde administracion o al pulsar "cerrar todas las sesiones",
-- la version sube y todos los tokens anteriores dejan de servir aunque su
-- firma siga siendo valida.
--
-- Se ejecuta en ferreteria_usuarios, conserva todas las cuentas y puede
-- repetirse de forma segura.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 18_0
-- =====================================================================

ALTER TABLE usuarios
    ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0;

COMMENT ON COLUMN usuarios.token_version IS
    'Version de sesion: se incrementa para revocar todos los JWT emitidos antes del cambio.';

-- El privilegio de tabla ya cubre la columna nueva. Se reafirma el mismo
-- conjunto que documenta init.sql (SELECT, INSERT, UPDATE).
GRANT SELECT, INSERT, UPDATE ON usuarios TO app_ferreteria;
