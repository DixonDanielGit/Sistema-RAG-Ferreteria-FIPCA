-- =====================================================================
-- Baja de la migracion 32.0 - Espejo DBISAM
--
-- ADVERTENCIA: elimina las tablas dbisam_* y todos los datos
-- sincronizados. No toca A2 ni las tablas del sistema.
--
-- Antes de ejecutarla, haga un respaldo manual:
--     pg_dump -Fc -d ferreteria_rag -f ferreteria_rag_antes_baja_32_0.dump
--
-- Ejecutar con:
--     venv\Scripts\python.exe scripts\aplicar_migracion.py 32_0 --baja --confirmar
-- =====================================================================

DROP TABLE IF EXISTS dbisam_sync_incidencia;
DROP TABLE IF EXISTS dbisam_sync_ejecucion;
DROP TABLE IF EXISTS dbisam_sync_estado;
DROP TABLE IF EXISTS dbisam_compra_linea;
DROP TABLE IF EXISTS dbisam_venta_linea;
DROP TABLE IF EXISTS dbisam_venta;
DROP TABLE IF EXISTS dbisam_anulacion;
DROP TABLE IF EXISTS dbisam_existencia;
DROP TABLE IF EXISTS dbisam_precio;
DROP TABLE IF EXISTS dbisam_producto_proveedor;
DROP TABLE IF EXISTS dbisam_proveedor;
DROP TABLE IF EXISTS dbisam_tasa;
DROP TABLE IF EXISTS dbisam_deposito;
DROP TABLE IF EXISTS dbisam_categoria;
DROP TABLE IF EXISTS dbisam_producto;
