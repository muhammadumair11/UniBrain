"""Meaning search is required: the embedding model must load, with no fallback."""

import pytest

from brain.meaning import embed
from brain.meaning.embed import DEFAULT_MODEL, MeaningUnavailable, choose, configured_model
from brain.onboarding.setup import health


@pytest.fixture(autouse=True)
def _no_env_model(monkeypatch):
    monkeypatch.delenv("UNIBRAIN_EMBEDDING_MODEL", raising=False)
    monkeypatch.delenv("BRAIN_EMBEDDING_MODEL", raising=False)
    embed.load_model.cache_clear()
    yield
    embed.load_model.cache_clear()


def test_unconfigured_vault_uses_the_default_model(tmp_path):
    assert configured_model(tmp_path) == DEFAULT_MODEL


def test_meaning_yaml_and_env_override_the_default(tmp_path, monkeypatch):
    (tmp_path / "_brain").mkdir()
    (tmp_path / "_brain/meaning.yaml").write_text("model: custom/model\n", encoding="utf-8")
    assert configured_model(tmp_path) == "custom/model"
    monkeypatch.setenv("UNIBRAIN_EMBEDDING_MODEL", "env/model")
    assert configured_model(tmp_path) == "env/model"


def test_choose_raises_instead_of_falling_back(tmp_path, monkeypatch):
    def broken(self, model):
        raise OSError("download failed")

    monkeypatch.setattr(embed.FastEmbedder, "__init__", broken)
    with pytest.raises(MeaningUnavailable) as raised:
        choose(tmp_path)
    assert "download failed" in str(raised.value)
    assert raised.value.fix


def test_doctor_reports_a_meaning_problem(local, monkeypatch):
    def broken(self, model):
        raise OSError("download failed")

    monkeypatch.setattr(embed.FastEmbedder, "__init__", broken)
    findings = {finding.name: finding for finding in health.vault(local)}
    meaning = findings["meaning"]
    assert meaning.status == "problem"
    assert "download failed" in meaning.detail
    assert "doctor" in meaning.fix


def test_doctor_names_the_working_backend(local, monkeypatch):
    class Stub:
        def __init__(self, model):
            self.name = f"fastembed:{model}"

        def embed(self, texts):
            return [[0.0] for _ in texts]

    monkeypatch.setattr(embed, "FastEmbedder", Stub)
    findings = {finding.name: finding for finding in health.vault(local)}
    assert findings["meaning"].status == "ok"
    assert "fastembed:" in findings["meaning"].detail
