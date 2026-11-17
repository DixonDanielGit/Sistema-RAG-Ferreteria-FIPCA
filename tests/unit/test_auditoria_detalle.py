"""Pruebas del saneado del detalle de auditoria (RF-05.1)."""

from __future__ import annotations

from app.core.logging import _detalle_para_bitacora, sanear_detalle


class TestSanearDetalle:
    def test_redacta_claves_sensibles_sin_importar_mayusculas_ni_acentos(self):
        limpio = sanear_detalle(
            {
                "password": "uno",
                "Password_Confirmacion": "dos",
                "contraseña": "tres",
                "hash_password": "cuatro",
                "token": "cinco",
                "clave_temporal": "seis",
                "usuario": "ana",
            }
        )

        for campo in (
            "password",
            "Password_Confirmacion",
            "contraseña",
            "hash_password",
            "token",
            "clave_temporal",
        ):
            assert limpio[campo] == "[redactado]"
        assert limpio["usuario"] == "ana"

    def test_redacta_en_objetos_anidados_y_listas(self):
        limpio = sanear_detalle(
            {
                "antes": {"rol": "admin", "token": "x"},
                "historial": [{"password": "y", "rol": "ventas"}],
            }
        )

        assert limpio["antes"] == {"rol": "admin", "token": "[redactado]"}
        assert limpio["historial"] == [{"password": "[redactado]", "rol": "ventas"}]

    def test_conserva_tipos_json_y_recorta_textos_largos(self):
        limpio = sanear_detalle({"activo": True, "total": 3, "nota": "z" * 2000})

        assert limpio["activo"] is True
        assert limpio["total"] == 3
        assert len(limpio["nota"]) == 500

    def test_limita_la_cantidad_de_elementos(self):
        limpio = sanear_detalle({f"dato_{indice}": indice for indice in range(80)})

        assert len(limpio) == 50
        assert "dato_0" in limpio
        assert "dato_79" not in limpio


class TestDetalleParaBitacora:
    def test_un_detalle_vacio_no_se_guarda(self):
        assert _detalle_para_bitacora(None) is None
        assert _detalle_para_bitacora({}) is None

    def test_aplica_el_saneado_completo(self):
        detalle = _detalle_para_bitacora(
            {"password_confirmacion": "secreto", "operacion": "alta_cuenta"}
        )

        assert detalle["password_confirmacion"] == "[redactado]"
        assert detalle["operacion"] == "alta_cuenta"

    def test_un_detalle_desmedido_se_resume(self):
        grande = {f"dato_{indice}": "x" * 500 for indice in range(50)}

        detalle = _detalle_para_bitacora(grande)

        assert set(detalle) == {"resumen"}
        assert len(detalle["resumen"]) <= 500
