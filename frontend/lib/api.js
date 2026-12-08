// Petit client HTTP pour parler a l'API FastAPI (etapes 3, 5 et 6).
// L'adresse de l'API peut etre changee avec la variable NEXT_PUBLIC_API_URL.
export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

export async function api(path, { token, method = "GET", body } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(`The API is not reachable at ${API_URL}. Is uvicorn running?`, 0);
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data && data.detail;
    const message = typeof detail === "string" ? detail : detail ? JSON.stringify(detail) : response.statusText;
    throw new ApiError(message, response.status);
  }
  return data;
}

// Le jeton est garde dans l'onglet (sessionStorage) : il disparait quand on ferme l'onglet.
export const session = {
  get(key) {
    try {
      return window.sessionStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key, value) {
    try {
      window.sessionStorage.setItem(key, value);
    } catch {
      /* stockage indisponible : on continue sans memoriser */
    }
  },
  remove(key) {
    try {
      window.sessionStorage.removeItem(key);
    } catch {
      /* rien a faire */
    }
  },
};

export function shortId(id) {
  return id ? `${id.slice(0, 8)}...` : "";
}

export function formatDate(value) {
  return value ? String(value).slice(0, 10) : "-";
}
