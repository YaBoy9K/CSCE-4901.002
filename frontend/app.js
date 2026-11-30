/*
 * Owner:     Trevor Levy
 * Branch:    trevor/instructor-api-integration
 * What:      Instructor dashboard now shows LIVE data from the backend:
 *            active attempts, student, scenario, status, high-level progress
 *            events and the validation result. The Sprint 2 demo data is gone;
 *            if the backend is down the page says so instead of faking rows.
 *            Refreshes automatically every 10 seconds.
 * Why Trevor: Instructor frontend integration is his task.
 * Depends on: Muddabir's GET /api/instructor/dashboard (docs/backend-api.md).
 *            Never talks to the Scenario Manager or Docker.
 * Needed by: Nobody else; this is the end of the chain (Instructor sees result).
 */
const API_BASE = (window.DNE_CONFIG && window.DNE_CONFIG.apiBase) || "http://localhost:8000";
const API_URL = `${API_BASE}/api/instructor/dashboard`;
const SCENARIOS_URL = `${API_BASE}/api/scenarios`;
const ASSIGN_URL = `${API_BASE}/api/assignments`;
const REFRESH_MS = 10000;

const state = {
  dashboard: null,
  selectedAttemptId: null,
  filter: "all",
};

const elements = {
  status: document.querySelector("#data-status"),
  attemptsTable: document.querySelector("#attempts-table"),
  progressStudent: document.querySelector("#progress-student"),
  progressContent: document.querySelector("#progress-content"),
  filter: document.querySelector("#attempt-filter"),
  closeProgress: document.querySelector("#close-progress"),
  toast: document.querySelector("#toast"),
};

function setText(selector, value) {
  const element = document.querySelector(selector);
  if (element) {
    element.textContent = value;
  }
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function setDataStatus(message, status) {
  elements.status.innerHTML = `<span class="status-dot status-dot-${status}" aria-hidden="true"></span>${message}`;
}

function renderSummary(summary) {
  setText("#active-labs", summary.activeLabs);
  setText("#active-labs-trend", summary.activeLabsTrend);
  setText("#students-in-progress", summary.studentsInProgress);
  setText("#students-in-progress-trend", summary.studentsInProgressTrend);
  setText("#completed-this-week", summary.completedThisWeek);
  setText("#completed-this-week-trend", summary.completedThisWeekTrend);
  setText("#needs-attention", summary.needsAttention);
  setText("#needs-attention-trend", summary.needsAttentionTrend);

  document.querySelector("#completed-this-week-trend").classList.add("positive");
  document.querySelector("#needs-attention-trend").classList.add("warning");
}

function statusBadge(attempt) {
  const statusClass = ["in-progress", "needs-attention", "completed"].includes(attempt.status)
    ? attempt.status
    : "in-progress";
  const dotClass = statusClass === "completed" ? "success" : statusClass === "needs-attention" ? "danger" : "warning";
  return `<span class="status-badge ${statusClass}"><span class="status-dot status-dot-${dotClass}" aria-hidden="true"></span>${escapeHtml(attempt.statusLabel)}</span>`;
}

const VALIDATION_LABELS = { pass: "PASS", fail: "FAIL", error: "Error", not_submitted: "Not submitted" };

function validationBadge(attempt) {
  const status = (attempt.validation && attempt.validation.status) || "not_submitted";
  const label = VALIDATION_LABELS[status] || status;
  return `<span class="result-badge result-${escapeHtml(status)}">${escapeHtml(label)}</span>`;
}

function validationDetails(attempt) {
  const validation = attempt.validation;
  if (!validation || validation.status === "not_submitted") {
    return '<p class="validation-empty">No validation requested yet.</p>';
  }
  const details = validation.details || {};
  const rows = Object.entries(details)
    .filter(([, value]) => value !== null && value !== undefined)
    .map(([key, value]) => `<dt>${escapeHtml(key.replaceAll("_", " "))}</dt><dd>${escapeHtml(value)}</dd>`)
    .join("");
  return `
    <div class="validation-block">
      <div class="validation-head">${validationBadge(attempt)}<small>${escapeHtml(validation.attempts)} check(s)</small></div>
      <p>${escapeHtml(validation.message || "")}</p>
      ${rows ? `<details><summary>Validator details (instructor only)</summary><dl class="validation-details">${rows}</dl></details>` : ""}
    </div>`;
}

function diagnosisBlock(attempt) {
  const diagnosis = attempt.diagnosis;
  if (!diagnosis) {
    return '<p class="validation-empty">No diagnosis submitted yet.</p>';
  }
  return `
    <div class="validation-block">
      <div class="validation-head"><strong>Student diagnosis</strong></div>
      <dl class="validation-details">
        <dt>root cause</dt><dd>${escapeHtml(diagnosis.rootCause)}</dd>
        <dt>fix applied</dt><dd>${escapeHtml(diagnosis.fixApplied)}</dd>
      </dl>
    </div>`;
}

function renderAttempts() {
  const attempts = state.dashboard.attempts.filter((attempt) => {
    return state.filter === "all" || attempt.status === state.filter;
  });

  if (!attempts.length) {
    elements.attemptsTable.innerHTML = '<tr><td class="table-empty" colspan="7">No attempts match this filter.</td></tr>';
    return;
  }

  elements.attemptsTable.innerHTML = attempts.map((attempt) => `
    <tr data-attempt-id="${escapeHtml(attempt.id)}" class="${attempt.id === state.selectedAttemptId ? "selected" : ""}">
      <td>
        <div class="student-cell">
          <span class="student-avatar" aria-hidden="true">${escapeHtml(attempt.initials)}</span>
          ${escapeHtml(attempt.student)}
        </div>
      </td>
      <td class="scenario-cell" title="${escapeHtml(attempt.scenario)}">${escapeHtml(attempt.scenario)}</td>
      <td>${statusBadge(attempt)}</td>
      <td>${validationBadge(attempt)}</td>
      <td class="progress-cell">
        <div class="progress-track" aria-hidden="true"><div class="progress-fill" style="width: ${Math.max(0, Math.min(100, Number(attempt.progress) || 0))}%"></div></div>
        <span class="progress-number">${escapeHtml(attempt.progress)}% complete</span>
      </td>
      <td>${escapeHtml(attempt.lastActivity)}</td>
      <td><button class="view-button" type="button" data-view-attempt="${escapeHtml(attempt.id)}">View</button></td>
    </tr>
  `).join("");

  elements.attemptsTable.querySelectorAll("tr[data-attempt-id]").forEach((row) => {
    row.addEventListener("click", () => selectAttempt(row.dataset.attemptId));
  });
}

function renderProgress(attempt) {
  if (!attempt) {
    elements.progressStudent.textContent = "Select a student";
    elements.progressContent.className = "progress-content empty-state";
    elements.progressContent.innerHTML = `
      <span class="empty-state-icon" aria-hidden="true">◌</span>
      <p>Select an active attempt to see structured troubleshooting events.</p>
    `;
    return;
  }

  elements.progressStudent.textContent = attempt.student;
  elements.progressContent.className = "progress-content";
  elements.progressContent.innerHTML = `
    <div class="attempt-summary">
      <div>
        <strong>${escapeHtml(attempt.scenario)}</strong>
        <small>${escapeHtml(attempt.elapsed)} elapsed · ${escapeHtml(attempt.progress)}% complete</small>
      </div>
      ${statusBadge(attempt)}
    </div>
    ${validationDetails(attempt)}
    ${diagnosisBlock(attempt)}
    <ol class="timeline">
      ${attempt.events.map((event) => `
        <li class="timeline-item ${event.type}">
          <span class="timeline-marker" aria-hidden="true"></span>
          <div class="timeline-copy">
            <strong>${escapeHtml(event.label)}</strong>
            <p>${escapeHtml(event.description)}</p>
            <time>${escapeHtml(event.timestamp)}</time>
          </div>
        </li>
      `).join("")}
    </ol>
  `;
}

function selectAttempt(attemptId) {
  const attempt = state.dashboard.attempts.find((candidate) => candidate.id === attemptId);
  if (!attempt) {
    return;
  }

  state.selectedAttemptId = attemptId;
  renderAttempts();
  renderProgress(attempt);
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("visible");
  window.clearTimeout(showToast.timeoutId);
  showToast.timeoutId = window.setTimeout(() => elements.toast.classList.remove("visible"), 3000);
}

function renderEmptyAttempts(message) {
  elements.attemptsTable.innerHTML = `<tr><td class="table-empty" colspan="7">${escapeHtml(message)}</td></tr>`;
}

async function loadDashboard() {
  try {
    const response = await fetch(API_URL, { headers: { Accept: "application/json" } });
    if (!response.ok) {
      throw new Error(`Dashboard API returned ${response.status}`);
    }

    state.dashboard = await response.json();
    setDataStatus(`Live backend data · updated ${new Date().toLocaleTimeString()}`, "success");
  } catch (error) {
    console.error("Could not load the instructor dashboard.", error);
    if (!state.dashboard) {
      setDataStatus("Backend unavailable · no data to show", "danger");
      renderEmptyAttempts("The backend is not reachable. Start it on port 8000 and this page will refresh itself.");
    } else {
      setDataStatus("Backend unavailable · showing last data received", "warning");
    }
    return;
  }

  renderSummary(state.dashboard.summary);
  if (!state.dashboard.attempts.length) {
    renderEmptyAttempts("No attempts yet. Rows appear when a student launches a lab.");
  } else {
    renderAttempts();
  }
  // Keep the selected attempt's timeline fresh across refreshes.
  const selected = state.dashboard.attempts.find((candidate) => candidate.id === state.selectedAttemptId);
  renderProgress(selected || null);
  if (!selected) {
    state.selectedAttemptId = null;
  }
}

elements.filter.addEventListener("change", (event) => {
  state.filter = event.target.value;
  if (!state.dashboard || !state.dashboard.attempts.length) {
    return;
  }
  renderAttempts();
});

elements.closeProgress.addEventListener("click", () => {
  state.selectedAttemptId = null;
  renderAttempts();
  renderProgress(null);
});

const assign = {
  panel: document.querySelector("#assign-panel"),
  form: document.querySelector("#assign-form"),
  scenario: document.querySelector("#assign-scenario"),
  student: document.querySelector("#assign-student"),
  due: document.querySelector("#assign-due"),
  submit: document.querySelector("#assign-submit"),
};

async function openAssignPanel() {
  assign.panel.hidden = false;
  try {
    const response = await fetch(SCENARIOS_URL, { headers: { Accept: "application/json" } });
    if (!response.ok) {
      throw new Error(`Scenarios API returned ${response.status}`);
    }
    const scenarios = await response.json();
    assign.scenario.innerHTML = scenarios
      .map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(s.title)} (${escapeHtml(s.difficulty)})</option>`)
      .join("");
  } catch (error) {
    console.error("Could not load scenarios.", error);
    showToast("Could not load scenarios. Is the backend running?");
    assign.panel.hidden = true;
    return;
  }
  assign.student.focus();
}

async function submitAssignment(event) {
  event.preventDefault();
  assign.submit.disabled = true;
  try {
    const response = await fetch(ASSIGN_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        scenario_id: Number(assign.scenario.value),
        student_name: assign.student.value.trim(),
        due_date: assign.due.value.trim() || null,
      }),
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(body.detail || `Assignment failed (${response.status})`);
    }
    showToast(`Assigned "${body.scenario_title}" to ${body.student_name}.`);
    assign.form.reset();
    assign.panel.hidden = true;
    loadDashboard();
  } catch (error) {
    showToast(error.message || "Could not create the assignment.");
  } finally {
    assign.submit.disabled = false;
  }
}

document.querySelector("#create-scenario-button").addEventListener("click", () => {
  if (assign.panel.hidden) {
    openAssignPanel();
  } else {
    assign.panel.hidden = true;
  }
});
document.querySelector("#assign-cancel").addEventListener("click", () => { assign.panel.hidden = true; });
assign.form.addEventListener("submit", submitAssignment);

setText("#today", new Date().toLocaleDateString(undefined, { weekday: "long", year: "numeric", month: "long", day: "numeric" }));

loadDashboard();
window.setInterval(loadDashboard, REFRESH_MS);
