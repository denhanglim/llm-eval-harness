from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from evals.web.routes import cases, drift, feedback, optimize, prompts, runs, summary

app = FastAPI(title="LLM Eval Harness")

app.include_router(summary.router)
app.include_router(runs.router)
app.include_router(cases.router)
app.include_router(prompts.router)
app.include_router(feedback.router)
app.include_router(optimize.router)
app.include_router(drift.router)

_static = Path(__file__).parent / "static"
if _static.exists():
    app.mount("/", StaticFiles(directory=str(_static), html=True), name="static")
