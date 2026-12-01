-- Migracion 24.0 - Capacidad de consulta de estadisticas de ventas
--
-- La capacidad se asigna al rol admin y queda disponible para delegarse
-- desde la gestion de roles. No se asigna por defecto al rol ventas.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 24_0

INSERT INTO permiso (clave, nombre, descripcion, orden) VALUES
    (
        'estadisticas:ventas:consultar',
        'Consultar estadisticas de ventas',
        'Consultar totales, tendencias y rankings del historial de ventas.',
        70
    )
ON CONFLICT (clave) DO UPDATE SET
    nombre = EXCLUDED.nombre,
    descripcion = EXCLUDED.descripcion,
    orden = EXCLUDED.orden;

INSERT INTO rol_permiso (id_rol, id_permiso)
SELECT r.id_rol, p.id_permiso
  FROM rol r
 CROSS JOIN permiso p
 WHERE LOWER(r.nombre) = 'admin'
   AND p.clave = 'estadisticas:ventas:consultar'
ON CONFLICT (id_rol, id_permiso) DO NOTHING;
