"""
Backend - the FastAPI routes. Thin: every route calls one Workspace method and returns its dict through the
schema. Start from the repo root:

    .venv/bin/uvicorn Backend.app:app --port 8000

The Workspace is built once at startup (data, models and back-tests from src/cache, then the baseline forecast).
The OpenAPI page (/docs) is the contract any client, human or program, can call.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from Backend import schemas
from Backend.workspace import Workspace

state = {}


@asynccontextmanager
async def lifespan(app):
    state["workspace"] = Workspace()
    yield


app = FastAPI(title="Flights to hotel guests", version="0.2", lifespan=lifespan,
              description="Extra hotel guests in Abu Dhabi from changes to the flight schedule. Every number carries "
                          "its provenance (measured / modelled / assumed / planner / not estimated) and an 80% range "
                          "calibrated on back-tests. No LLM inside: plain JSON functions for people and programs.")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


def workspace():
    return state["workspace"]


def not_found(error):
    return HTTPException(status_code=404, detail=f"{error.args[0]!r} is not in the forecast window")


# ---------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------

@app.get("/api/health", response_model=schemas.HealthResponse)
def health():
    return workspace().health()


@app.get("/api/dates", response_model=schemas.DatesResponse)
def dates():
    return workspace().dates()


@app.get("/api/routes", response_model=list[schemas.RouteInfo])
def routes():
    return workspace().routes()


@app.get("/api/countries", response_model=list[schemas.CountryInfo])
def countries():
    return workspace().countries()


@app.get("/api/route", response_model=schemas.RouteCard)
def route_card(route: str = Query(..., description="country | city | airline")):
    try:
        return workspace().route_card(route)
    except KeyError as error:
        raise not_found(error)


@app.get("/api/rank", response_model=list[schemas.RankRow])
def rank(start: str | None = None, end: str | None = None):
    return workspace().rank(start, end)


# ---------------------------------------------------------------------
# Scenario and what sits around it
# ---------------------------------------------------------------------

@app.post("/api/scenario", response_model=schemas.ScenarioResponse)
def scenario(request: schemas.ScenarioRequest):
    try:
        return workspace().scenario(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.post("/api/report", response_model=schemas.ReportResponse)
def report(request: schemas.ScenarioRequest):
    try:
        return workspace().report(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.post("/api/precedents", response_model=schemas.PrecedentsResponse)
def precedents(edit: schemas.Edit):
    return workspace().precedents(edit.model_dump())


@app.get("/api/why", response_model=schemas.WhyResponse)
def why(route: str, versus: str | None = None):
    try:
        return workspace().why(route, versus)
    except KeyError as error:
        raise not_found(error)


@app.post("/api/plan", response_model=schemas.PlanResponse)
def plan(request: schemas.PlanRequest):
    try:
        return workspace().plan(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.post("/api/money", response_model=schemas.MoneyResponse)
def money(request: schemas.MoneyRequest):
    return workspace().money(request)


# ---------------------------------------------------------------------
# Trust
# ---------------------------------------------------------------------

@app.get("/api/trust", response_model=schemas.TrustResponse)
def trust():
    return workspace().trust()


@app.get("/api/reveal", response_model=schemas.RevealResponse)
def reveal(group: str = "all", period: schemas.Period = "week"):
    try:
        return workspace().reveal(group, period)
    except KeyError as error:
        raise not_found(error)
