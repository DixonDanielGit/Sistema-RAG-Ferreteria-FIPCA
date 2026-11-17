-- =====================================================================
-- Migracion 15.0 - Cambio obligatorio de contrasena
--
-- El sistema no usa un servidor SMTP externo: cuando un administrador
-- restablece una clave, entrega una contrasena temporal y la persona debe
-- cambiarla en su siguiente inicio de sesion. Esta bandera permite que la
-- interfaz y la API exijan ese cambio sin depender del correo.
--
-- Se ejecuta en ferreteria_usuarios, conserva todas las cuentas y puede
-- repetirse de forma segura.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 15_0
-- =====================================================================

ALTER TABLE usuarios
    ADD COLUMN IF NOT EXISTS debe_cambiar_clave BOOLEAN NOT NULL DEFAULT FALSE;

COMMENT ON COLUMN usuarios.debe_cambiar_clave IS
    'TRUE cuando la clave vigente es temporal y debe cambiarse al iniciar sesion.';

-- El privilegio de tabla ya cubre las columnas nuevas. Se reafirma el mismo
-- conjunto que documenta init.sql (SELECT, INSERT, UPDATE) sin conceder
-- privilegios adicionales ni capacidades de administracion sobre la base.
GRANT SELECT, INSERT, UPDATE ON usuarios TO app_ferreteria;
