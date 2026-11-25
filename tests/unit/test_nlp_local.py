"""Comprobaciones del empaquetado local de spaCy y NLTK."""

from pathlib import Path


RAIZ = Path(__file__).resolve().parents[2]


def test_dependencias_nlp_fijadas():
    contenido = (RAIZ / "requirements.txt").read_text(encoding="utf-8").lower()

    assert "spacy==3.8.7" in contenido
    assert "nltk==3.9.2" in contenido
    assert "es_core_news_sm-3.8.0-py3-none-any.whl" in contenido


def test_docker_prepara_recursos_en_build_sin_descarga_en_servicio():
    dockerfile = (RAIZ / "Dockerfile").read_text(encoding="utf-8").lower()
    script = (RAIZ / "scripts" / "preparar_recursos_nlp.py").read_text(
        encoding="utf-8"
    ).lower()
    servicio = (RAIZ / "app" / "services" / "nlp_local.py").read_text(
        encoding="utf-8"
    ).lower()

    assert "nltk_data=/app/nltk_data" in dockerfile
    assert "preparar_recursos_nlp.py" in dockerfile
    assert "nltk.download" in script
    assert "punkt_tab" in script
    assert "stopwords" in script
    assert "nltk.download" not in servicio
    assert "spacy.load" in servicio
