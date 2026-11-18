-- =====================================================================
-- Migracion 17.0 - Ubicacion del producto dentro del catalogo original
--
-- El buscador permite abrir el catalogo de origen en el punto exacto del
-- producto. Para lograrlo, el ETL guarda donde quedo cada ficha dentro de su
-- archivo: la pagina en un PDF y la hoja/fila en un XLSX. En DOCX/TXT y en
-- los catalogos cargados antes de esta version la columna queda NULL y el
-- visor abre el archivo sin posicionar.
--
-- La forma del JSONB es:
--   PDF  -> {"pagina": 12, "texto_ancla": "ACM-1234"}
--   XLSX -> {"hoja": "Hoja1", "hoja_indice": 0, "cabecera": 3, "fila": 345}
--
-- Se ejecuta en ferreteria_rag, conserva todos los datos y puede repetirse
-- de forma segura.
--
-- Aplicar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 17_0
-- =====================================================================

ALTER TABLE productos
    ADD COLUMN IF NOT EXISTS origen_ubicacion JSONB;

COMMENT ON COLUMN productos.origen_ubicacion IS
    'Ubicacion de la ficha dentro del catalogo original: {"pagina", "texto_ancla"} para PDF y {"hoja", "hoja_indice", "cabecera", "fila"} para XLSX. NULL cuando el formato no permite posicionar o el catalogo es anterior a esta version.';

-- La columna nueva hereda el GRANT por tabla; se reafirma por disciplina.
GRANT SELECT, INSERT, UPDATE ON productos TO app_ferreteria;
