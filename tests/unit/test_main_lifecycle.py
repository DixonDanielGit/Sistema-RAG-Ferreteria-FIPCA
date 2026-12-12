import asyncio
from types import SimpleNamespace

from fastapi import FastAPI

from app import main


def test_ciclo_de_vida_inicia_y_detiene_alertas_sin_leer_dbisam(monkeypatch):
    async def ejecutar():
        eventos = {"alertas": asyncio.Event()}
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
                nombre="Sistema",
                version="1",
                entorno="test",
                dbisam_sync_habilitado=False,
            ),
        )
        monkeypatch.setattr(
            main,
            "_limpiar_previsualizaciones_vencidas",
            lambda _config: None,
        )
        monkeypatch.setattr(
            main.alertas_reposicion,
            "ejecutar_periodicamente",
            lambda: refrescador("alertas"),
        )
        monkeypatch.setattr(main, "cerrar_pools", lambda: None)

        async with main.ciclo_de_vida(FastAPI()):
            await asyncio.wait_for(eventos["alertas"].wait(), timeout=1)

        assert cancelaciones == ["alertas"]

    asyncio.run(ejecutar())
