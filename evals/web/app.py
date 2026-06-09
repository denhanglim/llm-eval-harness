from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from evals.web.routes import runs, cases, prompts, feedback, optimize

app = FastAPI(title="LLM Eval Harness")

app.include_router(runs.router)
app.include_router(cases.router)
app.include_router(prompts.router)
app.include_router(feedback.router)
app.include_router(optimize.router)

_static = Path(__file__).parent / "static"
if _static.exists():
    app.mount("/", StaticFiles(directory=str(_static), html=True), name="static")
