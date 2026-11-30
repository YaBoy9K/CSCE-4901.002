/*
 * Owner:     Trevor Levy
 * Branch:    trevor/instructor-api-integration
 * What:      Where the instructor dashboard finds the backend. Defaults to
 *            port 8000 on the host that served this page; set apiBase to a
 *            full URL if the backend runs elsewhere.
 * Why Trevor: Keeps environment settings out of app.js.
 * Needed by: frontend/app.js (Trevor). The backend's CORS list (Muddabir)
 *            allows http://localhost:8080; add other origins with DNE_CORS_ORIGINS.
 */
window.DNE_CONFIG = {
  apiBase: window.location.hostname
    ? `${window.location.protocol}//${window.location.hostname}:8000`
    : "http://localhost:8000",
};
