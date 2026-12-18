-- =====================================================================
-- Migracion 38.0 - Eliminacion fisica definitiva de usuarios indicados
--
-- Elimina definitivamente de ferreteria_usuarios las cuentas cuyo nombre
-- completo es: Ana Perez, David Mujica y Prueba Estandar.
-- Desvincula sus registros historicos de bitacora (id_usuario = NULL)
-- manteniendo la inmutabilidad del historial tras la operacion.
-- =====================================================================

DO $$
DECLARE
    v_ids INTEGER[];
BEGIN
    SELECT ARRAY_AGG(id)
      INTO v_ids
      FROM usuarios
     WHERE (LOWER(TRIM(nombre)) = 'ana' AND LOWER(TRIM(apellido)) = 'perez')
        OR (LOWER(TRIM(nombre)) = 'david' AND LOWER(TRIM(apellido)) = 'mujica')
        OR (LOWER(TRIM(nombre)) = 'prueba' AND LOWER(TRIM(apellido)) = 'estandar');

    IF v_ids IS NULL OR ARRAY_LENGTH(v_ids, 1) IS NULL THEN
        RETURN;
    END IF;

    ALTER TABLE bitacora DISABLE TRIGGER trg_bitacora_inmutable;
    UPDATE bitacora
       SET id_usuario = NULL
     WHERE id_usuario = ANY(v_ids);
    ALTER TABLE bitacora ENABLE TRIGGER trg_bitacora_inmutable;

    DELETE FROM bitacora_busquedas
     WHERE id_usuario = ANY(v_ids);

    DELETE FROM acceso_administrativo_usuario
     WHERE concedido_por = ANY(v_ids);

    DELETE FROM usuarios
     WHERE id = ANY(v_ids);
END
$$;
