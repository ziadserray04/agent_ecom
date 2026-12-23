"""Etape 7 - Tests de l'observabilite Langfuse (sans reseau : un faux module langfuse)."""
import sys
import types
from contextlib import contextmanager

import pytest

from app import observability


@pytest.fixture
def cles(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    monkeypatch.setenv("LANGFUSE_ENABLED", "true")


@pytest.fixture
def faux_langfuse(monkeypatch):
    """Remplace le vrai paquet langfuse : rien ne part sur Internet."""
    appels = {}
    module = types.ModuleType("langfuse")
    sous_module = types.ModuleType("langfuse.langchain")

    @contextmanager
    def propagate_attributes(**attributs):
        appels["attributs"] = attributs
        yield
        appels["ferme"] = True

    class CallbackHandler:
        pass

    class Client:
        def flush(self):
            appels["flush"] = True

    module.propagate_attributes = propagate_attributes
    module.get_client = Client
    module.langchain = sous_module
    sous_module.CallbackHandler = CallbackHandler
    monkeypatch.setitem(sys.modules, "langfuse", module)
    monkeypatch.setitem(sys.modules, "langfuse.langchain", sous_module)
    return appels


def test_coupe_sans_cles(monkeypatch):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    assert observability.langfuse_active() is False
    with observability.suivi("client", "conv") as callbacks:
        assert callbacks == []


def test_coupe_par_interrupteur(cles, monkeypatch):
    monkeypatch.setenv("LANGFUSE_ENABLED", "false")
    assert observability.langfuse_active() is False


def test_trace_avec_client_et_conversation(cles, faux_langfuse):
    with observability.suivi("client-1", "conv-9") as callbacks:
        assert len(callbacks) == 1
    assert faux_langfuse["attributs"]["user_id"] == "client-1"
    assert faux_langfuse["attributs"]["session_id"] == "conv-9"
    assert faux_langfuse["attributs"]["trace_name"] == "support-chat"
    assert faux_langfuse["ferme"] is True


def test_une_erreur_de_langfuse_ne_casse_rien(cles, monkeypatch):
    vide = types.ModuleType("langfuse")  # paquet casse : il manque les fonctions attendues
    monkeypatch.setitem(sys.modules, "langfuse", vide)
    monkeypatch.setitem(sys.modules, "langfuse.langchain", types.ModuleType("langfuse.langchain"))
    with observability.suivi("client", "conv") as callbacks:
        assert callbacks == []
    observability.vider()  # ne leve pas d'erreur non plus


def test_vider_envoie_les_traces(cles, faux_langfuse):
    observability.vider()
    assert faux_langfuse["flush"] is True


def test_les_tests_n_envoient_rien_a_langfuse():
    assert observability.langfuse_active() is False  # coupe par tests/conftest.py
