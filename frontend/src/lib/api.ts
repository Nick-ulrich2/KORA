export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

const RETRY_STATUSES = new Set([502, 503, 504]);

function friendlyServerError(status: number): string {
  if (RETRY_STATUSES.has(status)) {
    return "Le serveur démarre ou est temporairement indisponible. Réessayez dans quelques secondes.";
  }
  return `Erreur HTTP ${status}`;
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export async function apiFetch<T = unknown>(
  url: string,
  options: RequestInit = {},
  onUnauthorized?: () => void
): Promise<T> {
  const maxAttempts = 2;
  let lastError: Error | null = null;

  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    let resp: Response;
    try {
      resp = await fetch(url, {
        credentials: "same-origin",
        ...options,
      });
    } catch (netErr) {
      if (attempt < maxAttempts) {
        await wait(2500);
        continue;
      }
      lastError = netErr instanceof Error ? netErr : new ApiError(friendlyServerError(503), 503);
      throw new ApiError(
        "Connexion au serveur impossible pour le moment. Vérifiez votre réseau et réessayez.",
        503
      );
    }

    if (resp.status === 401 && !url.includes("/auth/login")) {
      onUnauthorized?.();
      throw new ApiError("Session expirée", 401);
    }

    if (RETRY_STATUSES.has(resp.status) && attempt < maxAttempts) {
      await wait(3000);
      continue;
    }

    const ct = resp.headers.get("content-type") || "";
    const data = ct.includes("application/json") ? await resp.json() : null;
    if (!resp.ok) {
      const detail =
        (data && typeof data.detail === "string" && data.detail) ||
        friendlyServerError(resp.status);
      throw new ApiError(detail, resp.status);
    }
    return data as T;
  }

  throw lastError || new ApiError(friendlyServerError(503), 503);
}
