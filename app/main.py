"""FastAPI backend for DNE.

Owner: Muddabir Masood (branch muddabir/scenario-manager-integration).
Talks to the Scenario Manager over HTTP only (app/manager_client.py).
Contract: docs/backend-api.md
"""
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from . import service
from .database import connect, init_db
from .manager_client import ManagerClient
from .schemas import AssignmentIn, AttemptIn, SubmissionIn


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


DEV_ORIGINS = ["http://localhost:5173", "http://localhost:5174", "http://localhost:8080",
               "http://127.0.0.1:5173", "http://127.0.0.1:8080"]


def cors_origins() -> list[str]:
    """Localhost dev origins plus any in DNE_CORS_ORIGINS (comma-separated)."""
    extra = os.environ.get("DNE_CORS_ORIGINS", "")
    return DEV_ORIGINS + [o.strip().rstrip("/") for o in extra.split(",") if o.strip()]


app = FastAPI(title="DNE Backend", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(service.ApiError)
async def api_error(request, exc: service.ApiError):
    return JSONResponse({"error": exc.code, "detail": exc.detail}, status_code=exc.status_code)


_manager: ManagerClient | None = None


def get_manager() -> ManagerClient:
    global _manager
    if _manager is None:
        _manager = ManagerClient.from_env()
    return _manager


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "sprint3-integration"}


@app.get("/api/scenarios")
def scenarios():
    with connect() as conn:
        return service.list_scenarios(conn)


@app.get("/api/students")
def students():
    with connect() as conn:
        return service.list_students(conn)


@app.get("/api/assignments")
def assignments(student: str | None = None):
    with connect() as conn:
        return service.list_assignments(conn, student=student)


@app.post("/api/assignments")
def create_assignment(body: AssignmentIn):
    with connect() as conn:
        return service.create_assignment(conn, body.scenario_id, body.student_name, body.due_date)


@app.post("/api/attempts")
def create_attempt(body: AttemptIn):
    with connect() as conn:
        return service.create_attempt(conn, body.assignment_id)


@app.post("/api/attempts/{attempt_id}/launch")
def launch(attempt_id: int, mgr: ManagerClient = Depends(get_manager)):
    with connect() as conn:
        return service.launch(conn, mgr, attempt_id)


@app.post("/api/attempts/{attempt_id}/reset")
def reset(attempt_id: int, mgr: ManagerClient = Depends(get_manager)):
    with connect() as conn:
        return service.reset(conn, mgr, attempt_id)


@app.post("/api/attempts/{attempt_id}/submit")
def submit(attempt_id: int, body: SubmissionIn):
    with connect() as conn:
        return service.submit_diagnosis(conn, attempt_id, body.root_cause, body.fix_applied)


@app.post("/api/attempts/{attempt_id}/validate")
def validate(attempt_id: int, mgr: ManagerClient = Depends(get_manager)):
    with connect() as conn:
        return service.validate(conn, mgr, attempt_id)


@app.post("/api/attempts/{attempt_id}/stop")
def stop(attempt_id: int, mgr: ManagerClient = Depends(get_manager)):
    with connect() as conn:
        return service.stop(conn, mgr, attempt_id)


@app.get("/api/attempts/{attempt_id}/status")
def attempt_status(attempt_id: int, mgr: ManagerClient = Depends(get_manager)):
    with connect() as conn:
        return service.status(conn, mgr, attempt_id)


@app.get("/api/instructor/dashboard")
def instructor_dashboard():
    with connect() as conn:
        return service.dashboard(conn)
