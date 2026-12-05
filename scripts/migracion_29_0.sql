-- Migracion 29.0 - Indicador persistente para exportaciones del chat
--
-- Aplicar sobre ferreteria_usuarios despues de 28_0:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 29_0

ALTER TABLE chat_mensajes
    ADD COLUMN IF NOT EXISTS exportacion_disponible BOOLEAN NOT NULL DEFAULT FALSE;
