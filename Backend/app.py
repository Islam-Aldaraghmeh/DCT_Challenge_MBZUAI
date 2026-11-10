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
def routes(start: str | None = None, end: str | None = None):
    """Every route flying in the window with its facts and guests per 100 seats over [start, end] (default: the window)."""
    return workspace().routes(start, end)


@app.get("/api/countries", response_model=list[schemas.CountryInfo])
def countries(all: bool = False):
    """Countries with flights; with ?all=true every country of the world table (no flights: cities and airlines empty)."""
    return workspace().countries(include_all=all)


@app.get("/api/route", response_model=schemas.RouteCard)
def route_card(route: str = Query(..., description="country | city | airline")):
    try:
        return workspace().route_card(route)
    except (KeyError, ValueError) as error:
        raise not_found(error)


@app.get("/api/route/schedule", response_model=schemas.RouteSchedule)
def route_schedule(route: str = Query(..., description="country | city | airline")):
    try:
        return workspace().route_schedule(route)
    except KeyError as error:
        raise not_found(error)


@app.get("/api/schedules", response_model=list[schemas.RouteSchedule])
def schedules():
    return workspace().schedules()


@app.get("/api/country", response_model=schemas.CountryLookup)
def country(name: str):
    try:
        return workspace().country_lookup(name)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=f"{error.args[0]!r} is not in the world table")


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
    except (ValueError, KeyError, IndexError) as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.post("/api/report", response_model=schemas.ReportResponse)
def report(request: schemas.ScenarioRequest):
    try:
        return workspace().report(request)
    except (ValueError, KeyError, IndexError) as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.post("/api/guest_nights", response_model=schemas.GuestNightsResponse)
def guest_nights(request: schemas.ScenarioRequest):
    """Extra guest nights of a scenario (the departure model rolled forward before and after); same body as scenario."""
    try:
        return workspace().guest_nights(request)
    except (ValueError, KeyError, IndexError) as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.get("/api/average_stay", response_model=schemas.AverageStayResponse)
def average_stay():
    """Nights per guest by nationality and calendar month, from the published hotel data."""
    return workspace().average_stay()


@app.post("/api/chain", response_model=schemas.ChainResponse)
def chain(request: schemas.ScenarioRequest):
    """The conversion chain of a scenario, monthly, per changed route: every number with its source, its uncertainty
    and (for the model's rates) the three inputs that moved it. Same body as scenario."""
    try:
        return workspace().chain(request)
    except (ValueError, KeyError, IndexError) as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.post("/api/evidence", response_model=schemas.EvidenceResponse)
def evidence(request: schemas.ScenarioRequest):
    """Every step behind the scenario's number, per affected market, with its source; the Evidence tab."""
    try:
        return workspace().evidence(request)
    except (ValueError, KeyError, IndexError) as error:
        raise HTTPException(status_code=422, detail=str(error))


@app.post("/api/precedents", response_model=schemas.PrecedentsResponse)
def precedents(edit: schemas.Edit):
    try:
        return workspace().precedents(edit.model_dump())
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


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

@app.get("/api/evals", response_model=schemas.EvalsResponse)
def evals():
    """The Evals page: the challenge's questions with how each is tested, technical accuracy, practical accuracy."""
    return workspace().evals()


@app.get("/api/decision_metrics", response_model=schemas.DecisionMetricsResponse)
def decision_metrics():
    """Practical accuracy on held-out back-tests: would the planner's decision have been right."""
    return workspace().decision_metrics()


@app.get("/api/trust", response_model=schemas.TrustResponse)
def trust():
    return workspace().trust()


@app.get("/api/reveal", response_model=schemas.RevealResponse)
def reveal(group: str = "all", period: schemas.Period = "week"):
    try:
        return workspace().reveal(group, period)
    except KeyError as error:
        raise not_found(error)
