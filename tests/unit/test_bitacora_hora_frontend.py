from pathlib import Path


RAIZ_PROYECTO = Path(__file__).resolve().parents[2]


def test_bitacora_convierte_la_hora_utc_a_hora_de_caracas():
    codigo = (
        RAIZ_PROYECTO / "app" / "static" / "js" / "bitacora.js"
    ).read_text(encoding="utf-8")

    assert 'var zonaHoraria = "America/Caracas";' in codigo
    assert "timeZone: zonaHoraria" in codigo
    assert 'hora.slice(0, 8) + "Z"' in codigo
    assert "formatoPartes.formatToParts(instante)" in codigo
