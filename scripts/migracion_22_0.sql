-- =====================================================================
-- Migracion 22.0 - Historial privado de conversaciones del chat
--
-- Crea conversaciones y mensajes asociados a cada usuario. La API conserva
-- como maximo 50 conversaciones por cuenta y 500 mensajes por conversacion.
-- Se ejecuta en ferreteria_usuarios y puede repetirse de forma segura.
-- =====================================================================

CREATE TABLE IF NOT EXISTS chat_conversaciones (
    id_conversacion BIGSERIAL PRIMARY KEY,
    id_usuario INT NOT NULL,
    titulo VARCHAR(120) NOT NULL CHECK (length(trim(titulo)) > 0),
    creada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizada_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_chat_conversaciones_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chat_conversaciones_usuario
    ON chat_conversaciones (id_usuario, actualizada_en DESC, id_conversacion DESC);

CREATE TABLE IF NOT EXISTS chat_mensajes (
    id_mensaje BIGSERIAL PRIMARY KEY,
    id_conversacion BIGINT NOT NULL,
    rol VARCHAR(20) NOT NULL CHECK (rol IN ('usuario', 'asistente', 'sistema')),
    contenido VARCHAR(5000) NOT NULL CHECK (length(trim(contenido)) > 0),
    creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_chat_mensajes_conversacion
        FOREIGN KEY (id_conversacion) REFERENCES chat_conversaciones(id_conversacion)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chat_mensajes_conversacion
    ON chat_mensajes (id_conversacion, creado_en ASC, id_mensaje ASC);

GRANT SELECT, INSERT, UPDATE, DELETE ON chat_conversaciones TO app_ferreteria;
GRANT SELECT, INSERT, UPDATE, DELETE ON chat_mensajes TO app_ferreteria;
GRANT USAGE, SELECT ON SEQUENCE chat_conversaciones_id_conversacion_seq TO app_ferreteria;
GRANT USAGE, SELECT ON SEQUENCE chat_mensajes_id_mensaje_seq TO app_ferreteria;
