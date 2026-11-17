-- =====================================================================
-- Migracion 16.0 - Detalle estructurado de auditoria
--
-- La bitacora guardaba una frase plana por evento. Para las operaciones
-- sensibles de cuentas y roles se necesita conservar el estado anterior y
-- posterior (rol, capacidades, estado de la cuenta) sin exponer secretos.
-- Esta columna JSONB almacena ese detalle; la aplicacion elimina cualquier
-- clave relacionada con contrasenas, hashes o tokens antes de escribir.
--
-- Se ejecuta en ferreteria_usuarios, conserva todos los eventos y puede
-- repetirse de forma segura.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 16_0
-- =====================================================================

ALTER TABLE bitacora
    ADD COLUMN IF NOT EXISTS detalle JSONB;

COMMENT ON COLUMN bitacora.detalle IS
    'Metadatos estructurados del evento auditado (estado anterior y posterior); nunca contiene contrasenas, hashes ni tokens.';

-- La bitacora sigue siendo de solo insercion y consulta. Se reafirma el mismo
-- conjunto de privilegios que documenta init.sql, sin conceder UPDATE/DELETE.
GRANT SELECT, INSERT ON bitacora TO app_ferreteria;
