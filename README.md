# DNE Sprint 3: one website-controlled DNS lab

Sprint 3 connects the Sprint 2 pieces into one flow:

```
Instructor assigns DNS scenario -> Student sees it -> Launch Lab -> Backend
  -> Scenario Manager -> Docker lab + DNS fault -> SSH command to student
  -> student fixes it -> submits diagnosis -> Backend requests validation
  -> Scenario Manager runs the validator -> PASS / FAIL -> Instructor sees it
```

## Scope decisions

- **One live lab at a time.** A second launch gets `409 lab_busy`. Per-student isolation is Capstone 2.
- **Only the Scenario Manager touches Docker.** The backend talks to it over HTTP (`app/manager_client.py`); a test fails if `app/` imports `docker` or `subprocess`.
- **Reset means "back to the original broken state"**, not "fix DNS".
- **SSH host comes from `DNE_SSH_HOST`** (Scenario Manager config). Nothing is hard-coded.
- **Authentication is deferred.** Students pick their name; there are no logins or role checks yet.
- **`student` / `student` is the lab password for the Sprint 3 demo only.** It is intentionally temporary and shown in the student UI as such.

## Ports

| Piece | Port |
| --- | --- |
| Backend (FastAPI) | 8000 |
| Student app (Vite) | 5173 |
| Instructor page | 8080 |
| Scenario Manager (internal, localhost only) | 9000 |
| Lab SSH | 22001 |

## Run everything

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Scenario Manager (needs Docker; owns all lab control)
export DNE_SSH_HOST=<address students use to reach this machine>   # e.g. 192.168.x.x
export DNE_MANAGER_TOKEN=change-me
uvicorn scenario_manager.api:app --host 127.0.0.1 --port 9000

# 2. Backend (new terminal; same DNE_MANAGER_TOKEN)
export DNE_MANAGER_TOKEN=change-me
# Only needed when browsers on other computers open the frontends (localhost is always allowed):
export DNE_CORS_ORIGINS=http://<this machine's address>:5173,http://<this machine's address>:8080
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 3. Student app (new terminal)
cd frontend/student-app && npm install && npm run dev      # http://localhost:5173

# 4. Instructor page (new terminal)
python3 -m http.server 8080 --directory frontend           # http://localhost:8080
```

No Docker handy? Run the Scenario Manager with `DNE_RUNNER=fake`. It simulates the lab in
memory and adds `POST /dev/fake/student-fix` so you can play the student fixing DNS.

Settings: `DNE_SSH_HOST`, `DNE_SSH_PORT` (22001), `DNE_MANAGER_URL` (backend, default
`http://127.0.0.1:9000`), `DNE_MANAGER_TOKEN`, `DNE_DB_PATH`, `DNE_SEED_DEMO=1` (adds a demo assignment),
`DNE_CORS_ORIGINS` (backend, extra comma-separated browser origins on top of localhost),
`VITE_API_URL` (student app, default: port 8000 on the host that served the page). API shapes: `docs/backend-api.md`.

## Tests

```bash
pytest -q
```

Covers the Scenario Manager (single-lab rule, reset-to-broken, errors, token, restart) and the
backend wired to the manager's real HTTP contract (full flow, negative cases, upgrade of a Sprint 2 database).
Real Docker is not part of the automated tests: do the manual lab checklist in `docs/backend-api.md`.

## Current Progress

- Initial requirements completed
- Initial system design completed
- SSH-based student access selected
- Student Dashboard wireframe completed
- Instructor Dashboard wireframe completed
- Troubleshooting Lab wireframe completed
- Figma UI prototype created
- Initial frontend/backend responsibilities identified
- Initial Docker lab architecture planned
- Sprint 1 implementation tasks divided among team members

## Sprint 1 Prototype Goal

The first working prototype will use a DNS troubleshooting scenario.

The goal is to demonstrate:

Instructor assigns scenario
→ Student launches lab
→ Docker environment starts
→ Student receives SSH connection
→ Student troubleshoots through terminal
→ Student submits diagnosis
→ DNE validates repair
→ Instructor sees result

## Next Steps

- Configure Ubuntu/Docker development environment
- Create first DNS troubleshooting Docker lab
- Implement SSH access
- Begin frontend implementation
- Create backend API
- Create initial database models
- Connect frontend lab launch to Scenario Manager
- Implement reset and validation
- Test the complete DNS scenario

Current Sprint 2 Progress

- Ubuntu/Docker development environment configured
- DNS troubleshooting lab implemented
- Student SSH access implemented
- DNS fault injection implemented
- Repair reset implemented
- Automated DNS validation implemented
- Student frontend in development
- Instructor frontend in development
- Backend/API in development
- Scenario Manager integration planned next

## Frontend (instructor dashboard)

The instructor dashboard is in `frontend/` and shows live data from
`GET /api/instructor/dashboard` (no demo data any more; if the backend is down the
page says so). It is dependency-free. Serve it on **8080** (the backend uses 8000
and its CORS list allows localhost:8080; add other origins with `DNE_CORS_ORIGINS`):

```bash
python3 -m http.server 8080 --directory frontend
```

Open `http://localhost:8080` (or `http://<this machine's address>:8080` from another
computer). The page calls the backend on port 8000 of whichever host served it; if the
backend is elsewhere, edit `frontend/config.js`. The response shape is documented in
`docs/backend-api.md` and `docs/backend-data-plan.md`.

## Project Management

Trello:
https://trello.com/invite/b/6a95be6ca95b1e1943c04e4a/ATTI0d26a8b2d8340c311c854349c1f2e9f611DF734E/4901-capstone-sprint-0

Figma:
https://www.figma.com/make/n3W6NV8mwUJF5140j953I6/Design-UI-Front-End?fullscreen=1&t=sPnr1qWxoQIlGykE-1&code-node-id=0-6
