from app.services.dbisam_sync import _deduplicar


def test_deduplicar_conserva_ultimo_y_registra_incidencia():
    incidencias = []
    filas = [
        {"codigo": "A", "descripcion": "Viejo"},
        {"codigo": "B", "descripcion": "Unico"},
        {"codigo": "A", "descripcion": "Nuevo"},
    ]
    resultado = _deduplicar(filas, lambda r: r["codigo"], "dbisam_producto", incidencias)
    assert {r["codigo"]: r["descripcion"] for r in resultado} == {
        "A": "Nuevo",
        "B": "Unico",
    }
    assert len(incidencias) == 1
    assert incidencias[0]["motivo"] == "clave_duplicada"
    assert incidencias[0]["clave"] == "A"
