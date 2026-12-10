from fastapi.testclient import TestClient

from app.api.deps import usuario_actual
from app.api.v1 import sincronizacion
from app.main import app


def test_sincronizacion_estado_y_post_admin_y_permisos(bases_de_prueba, monkeypatch):
    client = TestClient(app)

    # Sin admin -> 403
    app.dependency_overrides[usuario_actual] = lambda: {"id_usuario": 2, "usuario": "vendedor", "rol": "usuario"}
    try:
        r_forb = client.get("/api/v1/sincronizacion/dbisam/estado")
        assert r_forb.status_code == 403
    finally:
        app.dependency_overrides.clear()

    # Admin -> 200 en GET estado
    app.dependency_overrides[usuario_actual] = lambda: {"id_usuario": 1, "usuario": "admin", "rol": "admin"}
    try:
        r_ok = client.get("/api/v1/sincronizacion/dbisam/estado")
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert "conjuntos" in body
        assert "en_curso" in body

        # Simular ejecucion en curso -> 409 en POST
        monkeypatch.setattr(sincronizacion, "consultar_uno", lambda *a, **kw: {"id_ejecucion": 99})
        r_conf = client.post(
            "/api/v1/sincronizacion/dbisam",
            headers={"Origin": "http://localhost:8000", "X-CSRF-Token": "tok"},
            cookies={"csrf_token": "tok"},
        )
        assert r_conf.status_code == 409
    finally:
        app.dependency_overrides.clear()
