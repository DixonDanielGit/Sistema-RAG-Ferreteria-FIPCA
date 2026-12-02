-- Migracion 26.0 - Estado del tour global por cuenta
--
-- Aplicar sobre ferreteria_usuarios. Guarda si cada cuenta ya completo (o
-- salto) el recorrido guiado que se muestra al iniciar sesion. La version
-- permite volver a mostrarlo cuando cambie el contenido de la guia.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 26_0

CREATE TABLE IF NOT EXISTS preferencias_tour (
    id_usuario INT PRIMARY KEY,
    tour_global_visto_en TIMESTAMPTZ,
    tour_global_version SMALLINT NOT NULL DEFAULT 0
        CHECK (tour_global_version >= 0),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_preferencia_tour_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id) ON DELETE CASCADE
);

GRANT SELECT, INSERT, UPDATE
    ON preferencias_tour TO app_ferreteria;

COMMENT ON TABLE preferencias_tour IS
    'Estado del tour global de bienvenida por cuenta';
