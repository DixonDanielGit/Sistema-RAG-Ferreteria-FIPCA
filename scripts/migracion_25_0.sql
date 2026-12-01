-- Migracion 25.0 - Preferencia personal del periodo inicial de ventas
--
-- Aplicar sobre ferreteria_usuarios. Cada cuenta puede iniciar en el mes
-- actual o en un rango personalizado guardado entre sesiones y dispositivos.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 25_0

CREATE TABLE IF NOT EXISTS preferencias_estadisticas_ventas (
    id_usuario INT PRIMARY KEY,
    periodo VARCHAR(20) NOT NULL DEFAULT 'mes_actual'
        CHECK (periodo IN ('mes_actual', 'personalizado')),
    fecha_desde DATE,
    fecha_hasta DATE,
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_preferencia_ventas_usuario
        FOREIGN KEY (id_usuario) REFERENCES usuarios(id) ON DELETE CASCADE,
    CONSTRAINT chk_preferencia_ventas_rango
        CHECK (
            (periodo = 'mes_actual'
                AND fecha_desde IS NULL AND fecha_hasta IS NULL)
            OR
            (periodo = 'personalizado'
                AND fecha_desde IS NOT NULL AND fecha_hasta IS NOT NULL
                AND fecha_desde <= fecha_hasta
                AND fecha_hasta - fecha_desde <= 3660)
        )
);

GRANT SELECT, INSERT, UPDATE
    ON preferencias_estadisticas_ventas TO app_ferreteria;

COMMENT ON TABLE preferencias_estadisticas_ventas IS
    'Preferencia del período inicial del módulo de estadísticas de ventas por cuenta';
