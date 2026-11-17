-- Migracion 14.0 - Pesos del Buscador Comercial.
--
-- La medicion de la Semana 5 mostro que un tsvector sin pesos hacia competir
-- el nombre del producto con descripciones largas y proveedores. Esta
-- migracion separa el texto en cuatro niveles para que ts_rank priorice lo
-- que la persona escribe:
--
--   A -> nombre del producto
--   B -> codigo, codigo interno y marca
--   C -> presentacion y unidad de medida
--   D -> descripcion y ubicacion
--
-- La columna se reemplaza (DROP + ADD) para que PostgreSQL recalcule el
-- tsvector de todas las filas con la nueva expresion. El indice GIN se
-- recrea al final. No toca vectores, embeddings ni datos de inventario.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 14_0

DROP INDEX IF EXISTS idx_productos_texto_busqueda;

ALTER TABLE productos
    DROP COLUMN IF EXISTS texto_busqueda;

ALTER TABLE productos
    ADD COLUMN texto_busqueda tsvector
    GENERATED ALWAYS AS (
        setweight(
            to_tsvector('spanish'::regconfig, coalesce(nombre, '')),
            'A'
        ) ||
        setweight(
            to_tsvector(
                'spanish'::regconfig,
                coalesce(codigo, '') || ' ' ||
                coalesce(codigo_interno, '') || ' ' ||
                coalesce(marca, '')
            ),
            'B'
        ) ||
        setweight(
            to_tsvector(
                'spanish'::regconfig,
                coalesce(presentacion, '') || ' ' ||
                coalesce(unidad_medida, '')
            ),
            'C'
        ) ||
        setweight(
            to_tsvector(
                'spanish'::regconfig,
                coalesce(descripcion, '') || ' ' ||
                coalesce(ubicacion, '')
            ),
            'D'
        )
    ) STORED;

COMMENT ON COLUMN productos.texto_busqueda IS
    'Vector de texto en espanol con pesos A/B/C/D para el Buscador Comercial; se recalcula automaticamente.';

CREATE INDEX IF NOT EXISTS idx_productos_texto_busqueda
    ON productos USING gin (texto_busqueda);

ANALYZE productos;
