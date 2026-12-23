import { API_BASE } from "./constants.js";

/**
 * Единый HTTP-клиент приложения с обработкой JSON-ошибок FastAPI.
 */
export async function apiRequest(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });
  let data = null;
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    try {
      data = await res.json();
    } catch {
      data = null;
    }
  } else {
    try {
      data = await res.text();
    } catch {
      data = null;
    }
  }
  if (!res.ok) {
    const detail =
      (data && typeof data === "object" && (data.detail || data.message || data.error)) ||
      (typeof data === "string" && data.trim()) ||
      `Ошибка HTTP ${res.status}`;
    const err = new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}
