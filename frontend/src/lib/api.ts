export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function apiFetch<T = unknown>(
  url: string,
  options: RequestInit = {},
  onUnauthorized?: () => void
): Promise<T> {
  const resp = await fetch(url, {
    credentials: "same-origin",
    ...options,
  });
  if (resp.status === 401 && !url.includes("/auth/login")) {
    onUnauthorized?.();
    throw new ApiError("Session expirée", 401);
  }
  const ct = resp.headers.get("content-type") || "";
  const data = ct.includes("application/json") ? await resp.json() : null;
  if (!resp.ok) {
    const detail = (data && typeof data.detail === "string" && data.detail) || `HTTP ${resp.status}`;
    throw new ApiError(detail, resp.status);
  }
  return data as T;
}
