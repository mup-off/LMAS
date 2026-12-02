// Small fetch wrapper for the Django REST API with JWT login and automatic token refresh.

const TOKENS_KEY = "lmas.tokens";

function readTokens() {
  try {
    return JSON.parse(localStorage.getItem(TOKENS_KEY)) || null;
  } catch {
    return null;
  }
}

function writeTokens(tokens) {
  try {
    if (tokens) localStorage.setItem(TOKENS_KEY, JSON.stringify(tokens));
    else localStorage.removeItem(TOKENS_KEY);
  } catch {
    /* storage unavailable: session lasts until reload */
  }
}

let tokens = readTokens();
let onLogout = () => {};

export function setLogoutHandler(fn) {
  onLogout = fn;
}

export function getAccessToken() {
  return tokens?.access || null;
}

export function hasSession() {
  return Boolean(tokens?.access);
}

export class ApiError extends Error {
  constructor(status, data) {
    super(formatError(data) || `Request failed (${status})`);
    this.status = status;
    this.data = data;
  }
}

/** Turn DRF error bodies ({detail}, {field: [msg]}, [msg]) into one readable line. */
function formatError(data) {
  if (!data) return "";
  if (typeof data === "string") return data;
  if (Array.isArray(data)) return data.map(formatError).join(" ");
  if (data.detail) return String(data.detail);
  return Object.entries(data)
    .map(([field, msg]) => `${field === "non_field_errors" ? "" : field + ": "}${formatError(msg)}`)
    .join(" · ");
}

async function refreshAccess() {
  if (!tokens?.refresh) return false;
  const res = await fetch("/api/auth/token/refresh/", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh: tokens.refresh }),
  });
  if (!res.ok) return false;
  const data = await res.json();
  tokens = { ...tokens, access: data.access };
  writeTokens(tokens);
  return true;
}

export async function api(path, { method = "GET", body, params, retry = true } = {}) {
  const url = new URL(`/api/${path.replace(/^\//, "")}`, window.location.origin);
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, v);
  });
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (tokens?.access) headers.Authorization = `Bearer ${tokens.access}`;

  const res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });

  if (res.status === 401 && retry && tokens?.refresh) {
    if (await refreshAccess()) return api(path, { method, body, params, retry: false });
    logout();
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data);
  return data;
}

/** Fetch every page of a paginated list endpoint. */
export async function apiAll(path, params = {}) {
  let page = 1;
  const rows = [];
  for (;;) {
    const data = await api(path, { params: { ...params, page, page_size: 1000 } });
    rows.push(...data.results);
    if (!data.next) return rows;
    page += 1;
  }
}

/** Download a file from the API (with the sign-in token) and save it under `filename`. */
export async function download(path, params, filename) {
  const url = new URL(`/api/${path.replace(/^\//, "")}`, window.location.origin);
  Object.entries(params || {}).forEach(([k, v]) => url.searchParams.set(k, v));
  const res = await fetch(url, { headers: tokens?.access ? { Authorization: `Bearer ${tokens.access}` } : {} });
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => null));
  const blob = await res.blob();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}

export async function login(username, password) {
  const data = await api("auth/token/", { method: "POST", body: { username, password }, retry: false });
  tokens = { access: data.access, refresh: data.refresh };
  writeTokens(tokens);
}

export function logout() {
  tokens = null;
  writeTokens(null);
  onLogout();
}
