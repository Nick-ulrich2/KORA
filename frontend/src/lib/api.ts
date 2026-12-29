export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export interface ApiFetchOptions extends RequestInit {
  skipSlowBar?: boolean;
}

export type SlowRequestPhase = "idle" | "active" | "finishing";
type SlowListener = (phase: SlowRequestPhase) => void;

const slowListeners = new Set<SlowListener>();
let inFlightCount = 0;
let slowTimer: number | null = null;
let finishTimer: number | null = null;
let slowPhase: SlowRequestPhase = "idle";

function emitSlowPhase(next: SlowRequestPhase) {
  if (slowPhase === next) return;
  slowPhase = next;
  slowListeners.forEach((cb) => cb(next));
}

export function subscribeSlowRequest(listener: SlowListener): () => void {
  slowListeners.add(listener);
  listener(slowPhase);
  return () => {
    slowListeners.delete(listener);
  };
}

function beginTrackedRequest() {
  inFlightCount += 1;
  if (finishTimer !== null) {
    window.clearTimeout(finishTimer);
    finishTimer = null;
  }
  if (slowPhase === "idle" && slowTimer === null) {
    slowTimer = window.setTimeout(() => {
      slowTimer = null;
      if (inFlightCount > 0) emitSlowPhase("active");
    }, 3000);
  }
}

function endTrackedRequest() {
  inFlightCount = Math.max(0, inFlightCount - 1);
  if (inFlightCount > 0) return;
  if (slowTimer !== null) {
    window.clearTimeout(slowTimer);
    slowTimer = null;
  }
  if (slowPhase === "active") {
    emitSlowPhase("finishing");
    finishTimer = window.setTimeout(() => {
      finishTimer = null;
      if (inFlightCount === 0) emitSlowPhase("idle");
    }, 380);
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
  options: ApiFetchOptions = {},
  onUnauthorized?: () => void
): Promise<T> {
  const { skipSlowBar = false, ...fetchOpts } = options;
  const maxAttempts = 2;
  let lastError: Error | null = null;
  const tracked = typeof window !== "undefined" && !skipSlowBar;
  if (tracked) beginTrackedRequest();

  try {
    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      let resp: Response;
      try {
        resp = await fetch(url, {
          credentials: "same-origin",
          ...fetchOpts,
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
  } finally {
    if (tracked) endTrackedRequest();
  }
}
