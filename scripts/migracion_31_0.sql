-- Migracion 31.0 - Marca persistente de mensajes administrativos del chat
--
-- Aplicar sobre ferreteria_usuarios despues de 30_0:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 31_0

ALTER TABLE chat_mensajes
    ADD COLUMN IF NOT EXISTS modo_administrativo BOOLEAN NOT NULL DEFAULT FALSE;
