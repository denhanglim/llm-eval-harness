# evals/registry.py
import json
from dataclasses import asdict
from pathlib import Path
from typing import Optional
from evals.schema import PromptVersion


class PromptRegistry:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)

    def _file(self, hash: str) -> Path:
        return self.path / f"{hash}.json"

    def save(
        self,
        system_prompt: str,
        parent_hash: Optional[str] = None,
        optimizer_notes: Optional[str] = None,
    ) -> PromptVersion:
        version = PromptVersion.from_prompt(system_prompt, parent_hash, optimizer_notes)
        self._file(version.hash).write_text(json.dumps(asdict(version), indent=2))
        return version

    def load(self, hash: str) -> PromptVersion:
        f = self._file(hash)
        if not f.exists():
            raise FileNotFoundError(f"Prompt hash not found: {hash}")
        return PromptVersion(**json.loads(f.read_text()))

    def list_lineage(self, hash: str) -> list[PromptVersion]:
        versions = []
        current_hash: Optional[str] = hash
        while current_hash:
            v = self.load(current_hash)
            versions.append(v)
            current_hash = v.parent_hash
        return versions

    def list_all(self) -> list[PromptVersion]:
        return [PromptVersion(**json.loads(f.read_text())) for f in self.path.glob("*.json")]
