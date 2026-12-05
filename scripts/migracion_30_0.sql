-- Migracion 30.0 - Concesiones individuales de acceso a Administrativa
--
-- Aplicar sobre ferreteria_usuarios despues de 29_0:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 30_0

CREATE TABLE IF NOT EXISTS acceso_administrativo_usuario (
    id_usuario INT PRIMARY KEY,
    concedido_por INT NOT NULL,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_acceso_administrativo_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id) ON DELETE CASCADE,
    CONSTRAINT fk_acceso_administrativo_concedido_por
        FOREIGN KEY (concedido_por) REFERENCES usuarios(id) ON DELETE RESTRICT,
    CONSTRAINT chk_acceso_administrativo_sin_autoconcesion
        CHECK (id_usuario <> concedido_por)
);

GRANT SELECT, INSERT, DELETE
    ON acceso_administrativo_usuario TO app_ferreteria;
