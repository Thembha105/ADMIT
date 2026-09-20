// src/api/client.ts
// Single point of contact between the frontend and the FastAPI backend.
// Every API call in the app should go through `apiFetch()` (or the small
// helpers below it), not raw fetch() calls scattered in components.

const API_BASE_URL =
  import.meta.env.VITE_API_URL || "http://localhost:8000/api";

// Token storage

const TOKEN_KEY = "admit_token";


/* This is display/routing convenience only. It is NOT a security boundary -
 anyone can edit localStorage. Every endpoint re-derives the real role from
 the JWT server-side (dependencies.get_current_user -> require_permission),
 so tampering with this value changes what the UI offers, never what the API
 allows. */
const ROLE_KEY = "admit_role";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function getStoredRole(): string | null {
  return localStorage.getItem(ROLE_KEY);
}

export function setStoredRole(role: string): void {
  localStorage.setItem(ROLE_KEY, role);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(ROLE_KEY);
}

export function isLoggedIn(): boolean {
  return getToken() !== null;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  // Set true only for the login endpoint 
  skipAuth?: boolean;
}

// ADDED: an expired or invalid session ends at the login page.
function handleExpiredSession(): void {
  clearToken();
  if (typeof window !== "undefined" && window.location.pathname !== "/") {
    window.location.replace("/");
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const { method = "GET", body, skipAuth = false } = options;

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };

  if (!skipAuth) {
    const token = getToken();
    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  /* 401 means the token is missing/expired/invalid. CHANGED: besides
     clearing it, send the user back to the login page — before, they were
     left on the page with an "Invalid token" error. Not for the login
     request itself (skipAuth), where a 401 just means a wrong password. */
  if (response.status === 401 && !skipAuth) {
    handleExpiredSession();
  }

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`;
    try {
      const errorBody = await response.json();
      message = errorBody.detail || message;
    } catch {
      // response wasn't JSON so fall back to the generic message above
    }
    throw new ApiError(response.status, message);
  }

  // Some endpoints (e.g. DELETE) may return no body
  const text = await response.text();
  return text ? (JSON.parse(text) as T) : (undefined as T);
}


/* Separate from apiFetch because file uploads need FormData, not JSON,
 and must NOT set a Content-Type header manually - the browser sets
 the correct multipart boundary automatically.*/

export async function apiUpload<T>(
  path: string,
  files: File[],
  fieldName = "files"
): Promise<T> {
  const formData = new FormData();
  files.forEach((file) => formData.append(fieldName, file));

  const token = getToken();
  const headers: Record<string, string> = {};
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers,
    body: formData,
  });

  if (response.status === 401) {
    handleExpiredSession();
  }

  if (!response.ok) {
    let message = `Upload failed with status ${response.status}`;
    try {
      const errorBody = await response.json();
      message = errorBody.detail || message;
    } catch {
      // ignore
    }
    throw new ApiError(response.status, message);
  }

  return response.json() as Promise<T>;
}
/* Separate from apiFetch because a download's response body is binary
 (an .xlsx file), not JSON, apiFetch always tries to JSON.parse the body,
 which would throw on a real file. Returns the raw Blob plus whatever
filename the backend suggested via Content-Disposition, so the caller can
trigger a real browser "Save As" for it.*/

export function parseContentDispositionFilename(header: string): string | null {
  const encoded = header.match(/filename\*\s*=\s*(?:[\w-]+)''([^;]+)/i);
  if (encoded) {
    try {
      return decodeURIComponent(encoded[1].trim());
    } catch {
      // Malformed percent-encoding - fall through to the plain forms.
    }
  }

  const quoted = header.match(/filename\s*=\s*"([^"]+)"/i);
  if (quoted) return quoted[1];

  const bare = header.match(/filename\s*=\s*([^;]+)/i);
  if (bare) return bare[1].trim();

  return null;
}

export async function apiDownload(
  path: string
): Promise<{ blob: Blob; filename: string }> {
  const token = getToken();
  const headers: Record<string, string> = {};
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "GET",
    headers,
  });

  if (response.status === 401) {
    handleExpiredSession();
  }

  if (!response.ok) {
    let message = `Download failed with status ${response.status}`;
    try {
      const errorBody = await response.json();
      message = errorBody.detail || message;
    } catch {
      // response wasn't JSON - fall back to the generic message above
    }
    throw new ApiError(response.status, message);
  }

  const disposition = response.headers.get("Content-Disposition") || "";
  const filename = parseContentDispositionFilename(disposition) ?? "download.xlsx";

  const blob = await response.blob();
  return { blob, filename };
}

// -------------- Auth-specific helpers
// These match the shapes of LoginRequest / TokenResponse in backend/app/schemas/user.py- keep in sync if those change.

export interface LoginRequest {
  username: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user_id: number;
  role: string;
}

export async function login(
  credentials: LoginRequest
): Promise<TokenResponse> {
  const result = await apiFetch<TokenResponse>("/auth/login", {
    method: "POST",
    body: credentials,
    skipAuth: true,
  });
  setToken(result.access_token);
  // persist the role so a refresh doesn't drop the user back to login.
  setStoredRole(result.role);
  return result;
}

export function logout(): void {
  // clearToken() removes the role as well see its comment above.
  clearToken();
}