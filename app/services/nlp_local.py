"""Carga diferida de los recursos locales de lenguaje natural.

spaCy y NLTK se instalan en la imagen y sus recursos se conservan localmente.
Este modulo nunca llama a download(), y no realiza solicitudes de red.
"""

from __future__ import annotations

import os
import threading

import nltk
import spacy

NLTK_DATA = os.getenv("NLTK_DATA", "/app/nltk_data")
if NLTK_DATA not in nltk.data.path:
    nltk.data.path.insert(0, NLTK_DATA)

_candado = threading.Lock()
_nlp_es = None


def cargar_espanol():
    """Carga una sola vez el modelo pequeño de spaCy para español."""
    global _nlp_es
    if _nlp_es is None:
        with _candado:
            if _nlp_es is None:
                _nlp_es = spacy.load("es_core_news_sm")
    return _nlp_es
