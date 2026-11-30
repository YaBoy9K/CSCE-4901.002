# DNE Sprint 3 API contracts

Errors from both services are JSON: `{"error": "<code>", "detail": "<message>"}`.

## Backend (port 8000), called by the student and instructor UIs

| Method + path | Does |
| --- | --- |
| `GET /api/scenarios` | Scenario list |
| `GET /api/students` | Names that have assignments |
| `GET /api/assignments?student=NAME` | Assignments with `attempt_id`, `attempt_status`, `lab_state` |
| `POST /api/assignments` `{scenario_id, student_name, due_date?}` | Instructor assigns a scenario |
| `POST /api/attempts` `{assignment_id}` | Create (or reuse the open) attempt |
| `POST /api/attempts/{id}/launch` | Start the lab; returns attempt view with SSH info |
| `POST /api/attempts/{id}/reset` | Return the lab to its original broken state |
| `POST /api/attempts/{id}/submit` `{root_cause, fix_applied}` | Save the diagnosis |
| `POST /api/attempts/{id}/validate` | Run validation (needs a launched lab and a diagnosis) |
| `POST /api/attempts/{id}/stop` | End the lab, freeing the single lab slot |
| `GET /api/attempts/{id}/status` | Attempt view, lab state refreshed from the manager |
| `GET /api/instructor/dashboard` | Summary + attempts with events, validation, diagnosis |

Attempt view (student): `id, assignment_id, student_name, scenario_title, problem_description, status, progress,
lab_state, ssh_host, ssh_port, ssh_user, ssh_password, ssh_command, validation_status,
validation {status, message, checked_at, attempts}, diagnosis_submitted` (+ `manager_reachable` on status).
Validator internals (`details`) are only in the instructor dashboard.

`status`: `not_started`, `in-progress`, `completed`, `error`; the dashboard also reports computed `needs-attention`
(no activity for 30 min, `DNE_ATTENTION_MINUTES`). `lab_state`: `not_created`, `launching`, `running`, `resetting`, `failed`, `stopped`.

Error codes: `lab_busy` (409), `lab_not_running` (409), `diagnosis_required` (409), `attempt_completed` (409),
`invalid_submission` / `invalid_assignment` (400), `*_not_found` (404), `manager_unavailable` / `manager_error` (502).

A PASS completes the attempt and stops the lab so the next student can launch.

## Scenario Manager (port 9000, backend only; header `X-Manager-Token` when `DNE_MANAGER_TOKEN` is set)

| Method + path | Does |
| --- | --- |
| `POST /labs/{attempt_id}/launch` | Start lab with the fault in place -> `{state, ssh: {host, port, user, password}}`; `409 lab_busy` if another attempt owns the lab |
| `POST /labs/{attempt_id}/reset` | Back to broken state |
| `POST /labs/{attempt_id}/validate` | Validator JSON `{status: pass/fail, error, dns_server, expected_dns, resolved_ip, expected_ip}` |
| `GET /labs/{attempt_id}/status` | `{state, ssh, lab_busy, busy_attempt_id}` |
| `POST /labs/{attempt_id}/stop` | Tear down |

## Manual lab checklist (needs Docker; not covered by automated tests)

1. `DNE_RUNNER=docker`, start the manager, `POST /labs/1/launch`; `docker ps` shows four `dne-*` containers.
2. `ssh student@$DNE_SSH_HOST -p 22001` works (password `student`); `nslookup web.dne.local` fails, `curl 10.10.2.80` works.
3. Fix with `sudo sh -c 'echo nameserver 10.10.2.53 > /etc/resolv.conf'` (editing with `sed -i` fails on a mounted file); validate returns pass.
4. `POST /labs/1/reset`: DNS is broken again. `POST /labs/1/stop`: containers gone.
