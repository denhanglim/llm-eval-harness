from pathlib import Path
import yaml
from fastapi import APIRouter, Depends
from evals.web.deps import get_cases_path

router = APIRouter()


def _parse_cases(path: Path) -> list[dict]:
    data = yaml.safe_load(path.read_text()) or {}
    return data.get("cases", [])


@router.get("/api/cases")
def list_cases(cases_path: Path = Depends(get_cases_path)):
    return _parse_cases(cases_path)


@router.put("/api/cases")
def update_cases(payload: list[dict], cases_path: Path = Depends(get_cases_path)):
    cases_path.write_text(yaml.dump({"cases": payload}, allow_unicode=True))
    return {"saved": len(payload)}
