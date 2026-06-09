# tests/test_registry.py
import pytest
from pathlib import Path
from evals.registry import PromptRegistry
from evals.schema import PromptVersion


@pytest.fixture
def registry(tmp_path):
    return PromptRegistry(tmp_path / "prompts")


def test_save_and_load(registry):
    version = registry.save("You are a summariser.")
    loaded = registry.load(version.hash)
    assert loaded.system_prompt == "You are a summariser."
    assert loaded.hash == version.hash


def test_save_same_prompt_same_hash(registry):
    v1 = registry.save("Same prompt")
    v2 = registry.save("Same prompt")
    assert v1.hash == v2.hash


def test_load_missing_raises(registry):
    with pytest.raises(FileNotFoundError):
        registry.load("nonexistent")


def test_lineage_chain(registry):
    v1 = registry.save("Prompt v1")
    v2 = registry.save("Prompt v2", parent_hash=v1.hash)
    v3 = registry.save("Prompt v3", parent_hash=v2.hash)
    chain = registry.list_lineage(v3.hash)
    assert [v.hash for v in chain] == [v3.hash, v2.hash, v1.hash]


def test_list_all(registry):
    registry.save("A")
    registry.save("B")
    registry.save("C")
    assert len(registry.list_all()) == 3
