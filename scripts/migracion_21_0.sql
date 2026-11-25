-- =====================================================================
-- Migracion 21.0 - Historial central de busquedas
--
-- Registra cada busqueda real del catalogo para que las cuentas con la
-- capacidad ``consultar_historial_busquedas_global`` puedan consultar las
-- busquedas de cualquier usuario, incluidas las del rol administrador.
--
-- Es independiente del historial privado de 50 terminos por cuenta: borrar
-- ese historial no elimina estos eventos. La tabla solo admite insercion y
-- consulta desde la aplicacion.
--
-- Se ejecuta en ferreteria_usuarios y puede repetirse de forma segura.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 21_0
-- =====================================================================

CREATE TABLE IF NOT EXISTS bitacora_busquedas (
    id_evento BIGSERIAL PRIMARY KEY,
    id_usuario INT NOT NULL,
    consulta VARCHAR(200) NOT NULL CHECK (length(trim(consulta)) > 0),
    consultada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_bitacora_busquedas_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id)
        ON DELETE RESTRICT
);

-- El visor muestra primero los eventos mas recientes y filtra por usuario.
CREATE INDEX IF NOT EXISTS idx_bitacora_busquedas_fecha
    ON bitacora_busquedas (consultada_en DESC, id_evento DESC);

CREATE INDEX IF NOT EXISTS idx_bitacora_busquedas_usuario
    ON bitacora_busquedas (id_usuario, consultada_en DESC, id_evento DESC);

-- Capacidad independiente del rol: puede asignarse a cualquier perfil.
INSERT INTO permiso (clave, nombre, descripcion, orden) VALUES
    (
        'consultar_historial_busquedas_global',
        'Consultar historial global de busquedas',
        'Consultar las busquedas realizadas por cualquier cuenta del sistema.',
        60
    )
ON CONFLICT (clave) DO UPDATE SET
    nombre = EXCLUDED.nombre,
    descripcion = EXCLUDED.descripcion,
    orden = EXCLUDED.orden;

-- El rol administrador conserva el acceso total que ya define init.sql.
INSERT INTO rol_permiso (id_rol, id_permiso)
SELECT r.id_rol, p.id_permiso
  FROM rol r
 CROSS JOIN permiso p
 WHERE LOWER(r.nombre) = 'admin'
   AND p.clave = 'consultar_historial_busquedas_global'
ON CONFLICT (id_rol, id_permiso) DO NOTHING;

GRANT SELECT, INSERT ON bitacora_busquedas TO app_ferreteria;
GRANT USAGE, SELECT
    ON SEQUENCE bitacora_busquedas_id_evento_seq TO app_ferreteria;
