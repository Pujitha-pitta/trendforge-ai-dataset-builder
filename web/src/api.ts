import type { CollectRequest, CollectResult, Config, KagglePackage, Trends } from "./types";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    });
  } catch {
    throw new ApiError("Can't reach the TrendForge server. Is `python server.py` still running?", 0);
  }
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* keep the generic message */
    }
    throw new ApiError(message, response.status);
  }
  return response.json() as Promise<T>;
}

export const getConfig = () => request<Config>("/api/config");

export const collect = (body: CollectRequest) =>
  request<CollectResult>("/api/collect", { method: "POST", body: JSON.stringify(body) });

export const getTrends = (snapshotId: number, olderId?: number | null) => {
  const params = new URLSearchParams({ snapshot_id: String(snapshotId) });
  if (olderId != null) params.set("older_id", String(olderId));
  return request<Trends>(`/api/trends?${params}`);
};

export const packageExists = (slug: string) =>
  request<{ exists: boolean; path: string | null }>(`/api/kaggle/exists?${new URLSearchParams({ slug })}`);

export const prepareKaggle = (body: {
  snapshot_id: number | null;
  rows: unknown[] | null;
  username: string;
  slug: string;
  source_label: string;
  overwrite: boolean;
}) => request<KagglePackage>("/api/kaggle", { method: "POST", body: JSON.stringify(body) });
