import asyncio
from types import SimpleNamespace

from fastapi import FastAPI

from app import main


def test_ciclo_de_vida_carga_snapshot_y_detiene_refrescadores(monkeypatch):
    async def ejecutar():
        refrescos = []
        eventos = {"dbisam": asyncio.Event(), "alertas": asyncio.Event()}
        cancelaciones = []

        async def refrescador(nombre):
            eventos[nombre].set()
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                cancelaciones.append(nombre)
                raise

        monkeypatch.setattr(
            main,
            "get_settings",
            lambda: SimpleNamespace(
                nombre="Sistema", version="1", entorno="test"
            ),
        )
        monkeypatch.setattr(
            main,
            "_limpiar_previsualizaciones_vencidas",
            lambda _config: None,
        )
        monkeypatch.setattr(
            main.dbisam_snapshot,
            "refrescar_snapshot",
            lambda: refrescos.append("inicial"),
        )
        monkeypatch.setattr(
            main.dbisam_snapshot,
            "ejecutar_periodicamente",
            lambda: refrescador("dbisam"),
        )
        monkeypatch.setattr(
            main.alertas_reposicion,
            "ejecutar_periodicamente",
            lambda: refrescador("alertas"),
        )
        monkeypatch.setattr(main, "cerrar_pools", lambda: None)

        async with main.ciclo_de_vida(FastAPI()):
            assert refrescos == ["inicial"]
            await asyncio.wait_for(
                asyncio.gather(
                    eventos["dbisam"].wait(), eventos["alertas"].wait()
                ),
                timeout=1,
            )

        assert sorted(cancelaciones) == ["alertas", "dbisam"]

    asyncio.run(ejecutar())
