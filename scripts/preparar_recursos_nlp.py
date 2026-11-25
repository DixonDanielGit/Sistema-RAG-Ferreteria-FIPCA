"""Prepara recursos NLTK dentro de la imagen Docker.

Se ejecuta solo durante el build. El contenedor no descarga recursos al
arrancar ni cuando recibe una consulta.
"""

from pathlib import Path

import nltk


DESTINO = Path("/app/nltk_data")


def main() -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)
    for recurso in ("stopwords", "punkt_tab"):
        if not nltk.download(recurso, download_dir=str(DESTINO), quiet=True):
            raise RuntimeError(f"No se pudo preparar el recurso NLTK: {recurso}")


if __name__ == "__main__":
    main()
