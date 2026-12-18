-- Migracion 37.0 - Capacidad de consulta del chatbot
--
-- La capacidad se asigna al rol admin y queda disponible para delegarse
-- desde la gestion de roles. No se asigna por defecto al rol ventas.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 37_0

INSERT INTO permiso (clave, nombre, descripcion, orden) VALUES
    (
        'chat:consultar',
        'Consultar chatbot',
        'Usar el asistente de chat comercial para consultar catalogo, ventas e inventario.',
        80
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
   AND p.clave = 'chat:consultar'
ON CONFLICT (id_rol, id_permiso) DO NOTHING;
