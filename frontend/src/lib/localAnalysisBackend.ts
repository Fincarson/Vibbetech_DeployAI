export interface AnalysisStatus {
  ready: boolean;
  token: string;
  localNotes?: boolean;
  deepseekReady?: boolean;
  openrouterReady?: boolean;
}

export async function localAnalysisStatus(): Promise<AnalysisStatus | null> {
  try {
    const response = await fetch("/api/analysis/status", { cache: "no-store" });
    if (!response.ok || !response.headers.get("Content-Type")?.includes("application/json")) return null;
    const data = await response.json();
    return typeof data.ready === "boolean" && typeof data.token === "string" ? data : null;
  } catch {
    return null;
  }
}

export async function analysisRequest<T>(status: AnalysisStatus, route: "notes" | "reset-notes" | "refresh" | "case-notes" | "label-note" | "demo-labels", body?: unknown): Promise<T> {
  const path = route === "case-notes" ? "/api/local/support-notes" : `/api/analysis/${route}`;
  let response: Response;
  try {
    response = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: { "Content-Type": "application/json", "X-Campaign-Token": status.token },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
    throw new Error("Cannot reach the local Python server. Open the URL printed by open_dashboard.py and try again.");
  }
  if (response.status === 403) {
    throw new Error("The local Python server rejected this session. Open the current dashboard URL and try again.");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok || result === null) {
    throw new Error(result?.error || "The local Python analysis server did not respond. Reopen the dashboard and try again.");
  }
  return result as T;
}
