-- =====================================================================
-- Migracion 20.0 - Historial privado de busquedas
--
-- Conserva los terminos recientes por usuario para sugerirlos en el
-- buscador. La aplicacion mantiene el maximo de 50 terminos unicos.
--
-- Se ejecuta en ferreteria_usuarios y puede repetirse de forma segura.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 20_0
-- =====================================================================

CREATE TABLE IF NOT EXISTS historial_busquedas (
    id_historial BIGSERIAL PRIMARY KEY,
    id_usuario INT NOT NULL,
    consulta VARCHAR(200) NOT NULL CHECK (length(trim(consulta)) > 0),
    consulta_normalizada TEXT NOT NULL
        CHECK (length(trim(consulta_normalizada)) > 0),
    consultada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_historial_busquedas_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id)
        ON DELETE CASCADE,
    CONSTRAINT uq_historial_busquedas_usuario_consulta
        UNIQUE (id_usuario, consulta_normalizada)
);

CREATE INDEX IF NOT EXISTS idx_historial_busquedas_recientes
    ON historial_busquedas (id_usuario, consultada_en DESC, id_historial DESC);

GRANT SELECT, INSERT, UPDATE, DELETE
    ON historial_busquedas TO app_ferreteria;
GRANT USAGE, SELECT
    ON SEQUENCE historial_busquedas_id_historial_seq TO app_ferreteria;
