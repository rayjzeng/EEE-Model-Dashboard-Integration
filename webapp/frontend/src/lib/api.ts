import type {
  MetadataResponse,
  ResultData,
  ScenariosResponse,
  StatesResponse,
} from "./types";

const BASE = "/api";

async function fetchJson<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`${res.status} ${res.statusText}: ${url}`);
  }
  return res.json() as Promise<T>;
}

export function fetchScenarios(): Promise<ScenariosResponse> {
  return fetchJson(`${BASE}/scenarios`);
}

export function fetchStates(): Promise<StatesResponse> {
  return fetchJson(`${BASE}/states`);
}

export function fetchMetadata(): Promise<MetadataResponse> {
  return fetchJson(`${BASE}/metadata`);
}

export function fetchResults(
  scenarioId: string,
  state: string
): Promise<ResultData> {
  return fetchJson(`${BASE}/results/${scenarioId}/${state}`);
}
