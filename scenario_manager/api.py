"""HTTP face of the Scenario Manager. Only the backend calls this.

Owner: Zion Welsh (branch zion/scenario-manager).
Run:  uvicorn scenario_manager.api:app --host 127.0.0.1 --port 9000
"""
from fastapi import FastAPI
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from .config import Config
from .manager import LabError, LabManager
from .runner import FakeRunner, make_runner


def create_app(config: Config | None = None, runner=None) -> FastAPI:
    config = config or Config.from_env()
    runner = runner or make_runner(config)
    manager = LabManager(config, runner)

    app = FastAPI(title="DNE Scenario Manager", version="0.3.0")
    app.state.manager = manager
    app.state.runner = runner

    async def check_token(request, call_next):
        # Shared secret between backend and manager. Empty token = open (local dev only).
        if config.token and request.url.path != "/health":
            if request.headers.get("x-manager-token") != config.token:
                return JSONResponse({"error": "unauthorized", "detail": "Missing or wrong X-Manager-Token."},
                                    status_code=401)
        return await call_next(request)

    app.add_middleware(BaseHTTPMiddleware, dispatch=check_token)

    @app.exception_handler(LabError)
    async def lab_error(request, exc: LabError):
        body = {"error": exc.code, "detail": exc.detail}
        body.update(exc.extra)
        return JSONResponse(body, status_code=exc.status)

    @app.get("/health")
    def health():
        return {"status": "ok", "runner": config.runner}

    @app.post("/labs/{attempt_id}/launch")
    def launch(attempt_id: int):
        return manager.launch(attempt_id)

    @app.post("/labs/{attempt_id}/reset")
    def reset(attempt_id: int):
        return manager.reset(attempt_id)

    @app.post("/labs/{attempt_id}/validate")
    def validate(attempt_id: int):
        return manager.validate(attempt_id)

    @app.get("/labs/{attempt_id}/status")
    def status(attempt_id: int):
        return manager.status(attempt_id)

    @app.post("/labs/{attempt_id}/stop")
    def stop(attempt_id: int):
        return manager.stop(attempt_id)

    if isinstance(runner, FakeRunner):
        # Dev-only: lets demos and tests play the student without Docker or SSH.
        @app.post("/dev/fake/student-fix")
        def fake_fix():
            runner.student_fix()
            return {"ok": True}

    return app


app = create_app()
