-- Reversion parcial: limpia los datos cargados por 35.0 sin eliminar columnas (ver 34.0).
UPDATE dbisam_anulacion
   SET documento = NULL,
       fecha_emision = NULL
 WHERE documento IS NOT NULL
    OR fecha_emision IS NOT NULL;
