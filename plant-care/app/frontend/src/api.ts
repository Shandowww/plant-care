import type { ChatGPTSharing, ActionHistoryResponse, ActionResponse, CareAction, HealthResponse, HomeAssistantEntityResponse, Plant, PlantCreate, PlantDoctorDecision, PlantDoctorHistoryResponse, PlantDoctorOutcome, PlantDoctorResponse, PlantDoctorUsageResponse, PlantDoctorVisit, PlantEntityMapping, PlantResponse } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export type NotificationPreferences = { devices: string[]; persistent: boolean };

export async function getNotificationPreferences(): Promise<NotificationPreferences> {
  const response = await fetch(ingressRelative("/api/v1/notifications/preferences"));
  if (!response.ok) throw new Error("Notification preferences could not be loaded.");
  return response.json();
}

export async function getNotificationDevices(): Promise<string[]> {
  const response = await fetch(ingressRelative("/api/v1/notifications/devices"));
  if (!response.ok) throw new Error("Could not load notification devices. Please retry.");
  return response.json();
}

export function saveNotificationPreferences(value: NotificationPreferences): Promise<NotificationPreferences> {
  return jsonMutation("/api/v1/notifications/preferences", value);
}

export function testNotificationDevices(value: NotificationPreferences): Promise<{ accepted: string[]; failed: string[] }> {
  return jsonMutation("/api/v1/notifications/test", value);
}

export async function verifyGeminiSetup(): Promise<{ok: boolean; reason: string; message: string; model: string}> {
  return jsonMutation("/api/v1/plant-doctor/verify");
}

function ingressRelative(path: string): string {
  return path.replace(/^\/+/, "");
}

export async function getPlants(signal?: AbortSignal): Promise<PlantResponse> {
  const response = await fetch(ingressRelative("/api/v1/plants"), {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    throw new ApiError(response.status, "The plant data could not be loaded.");
  }
  return (await response.json()) as PlantResponse;
}

export async function login(password: string): Promise<void> {
  const response = await fetch(ingressRelative("/api/v1/auth/login"), {
    method: "POST",
    credentials: "same-origin",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
  });
  if (!response.ok) {
    const message = response.status === 429
      ? "Too many attempts. Please wait a moment."
      : "That password was not accepted.";
    throw new ApiError(response.status, message);
  }
}

function csrfToken(): string | undefined {
  const value = document.cookie.split("; ").find((cookie) => cookie.startsWith("plantcare_csrf="));
  return value ? decodeURIComponent(value.split("=").slice(1).join("=")) : undefined;
}

async function jsonMutation<T>(path: string, body?: unknown, method = "POST"): Promise<T> {
  const csrf = csrfToken();
  const response = await fetch(ingressRelative(path), {
    method,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new ApiError(response.status, payload?.detail ?? "The change could not be saved.");
  }
  return (await response.json()) as T;
}

export async function getActions(signal?: AbortSignal): Promise<ActionResponse> {
  const response = await fetch(ingressRelative("/api/v1/actions"), {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) throw new ApiError(response.status, "The care queue could not be loaded.");
  return (await response.json()) as ActionResponse;
}

export function createPlant(payload: PlantCreate): Promise<Plant> {
  return jsonMutation<Plant>("/api/v1/plants", payload);
}

export function updatePlant(plantId: string, payload: PlantCreate): Promise<Plant> {
  return jsonMutation<Plant>(`/api/v1/plants/${plantId}`, payload, "PATCH");
}

export async function uploadPlantPhoto(plantId: string, photo: File): Promise<Plant> {
  const body = new FormData();
  body.append("photo", photo);
  const csrf = csrfToken();
  const response = await fetch(ingressRelative(`/api/v1/plants/${plantId}/photo`), {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new ApiError(response.status, payload?.detail ?? "The photo could not be saved.");
  }
  return (await response.json()) as Plant;
}

export async function deletePlantPhoto(plantId: string): Promise<void> {
  const csrf = csrfToken();
  const response = await fetch(ingressRelative(`/api/v1/plants/${plantId}/photo`), {
    method: "DELETE",
    credentials: "same-origin",
    headers: csrf ? { "X-CSRF-Token": csrf } : {},
  });
  if (!response.ok) throw new ApiError(response.status, "The photo could not be deleted.");
}

export async function diagnosePlant(
  plantId: string, photo: File, symptoms = "", fallbackConsent = false, language: "en" | "he" = "en",
): Promise<PlantDoctorResponse> {
  const body = new FormData();
  body.append("consent", "true");
  body.append("photo", photo);
  body.append("symptoms", symptoms);
  body.append("fallback_consent", String(fallbackConsent));
  body.append("language", language);
  const csrf = csrfToken();
  const response = await fetch(ingressRelative(`/api/v1/plants/${plantId}/doctor`), {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      ...(csrf ? { "X-CSRF-Token": csrf } : {}),
    },
    body,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null) as { detail?: string } | null;
    throw new ApiError(response.status, payload?.detail ?? "Plant Doctor could not complete the check.");
  }
  return (await response.json()) as PlantDoctorResponse;
}

export async function getPlantDoctorUsage(signal?: AbortSignal): Promise<PlantDoctorUsageResponse> {
  const response = await fetch(ingressRelative("/api/v1/plant-doctor/usage"), {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) throw new ApiError(response.status, "Plant Doctor usage could not be loaded.");
  return (await response.json()) as PlantDoctorUsageResponse;
}

export function createDoctorRecommendation(plantId: string, recommendation: string, visitId: string | null): Promise<CareAction> {
  return jsonMutation<CareAction>(
    `/api/v1/plants/${plantId}/doctor/recommendation`,
    { recommendation, visit_id: visitId },
  );
}

export async function getPlantDoctorHistory(plantId: string, signal?: AbortSignal): Promise<PlantDoctorHistoryResponse> {
  const response = await fetch(ingressRelative(`/api/v1/plants/${plantId}/doctor/history`), {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) throw new ApiError(response.status, "Plant Doctor history could not be loaded.");
  return (await response.json()) as PlantDoctorHistoryResponse;
}

export function updatePlantDoctorFeedback(
  plantId: string,
  visitId: string,
  feedback: { decision?: PlantDoctorDecision; outcome?: PlantDoctorOutcome },
): Promise<PlantDoctorVisit> {
  return jsonMutation<PlantDoctorVisit>(
    `/api/v1/plants/${plantId}/doctor/history/${visitId}`,
    feedback,
    "PATCH",
  );
}

export async function getHomeAssistantEntities(signal?: AbortSignal): Promise<HomeAssistantEntityResponse> {
  const response = await fetch(ingressRelative("/api/v1/home-assistant/entities"), {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) throw new ApiError(response.status, "Home Assistant entities could not be loaded.");
  return (await response.json()) as HomeAssistantEntityResponse;
}

export function updatePlantEntityMapping(plantId: string, payload: PlantEntityMapping): Promise<PlantEntityMapping> {
  return jsonMutation<PlantEntityMapping>(`/api/v1/plants/${plantId}/entity-mapping`, payload, "PATCH");
}

export function syncHomeAssistant(): Promise<void> {
  return jsonMutation<void>("/api/v1/home-assistant/sync");
}

export async function archivePlant(plantId: string): Promise<void> {
  const csrf = csrfToken();
  const response = await fetch(ingressRelative(`/api/v1/plants/${plantId}`), {
    method: "DELETE",
    credentials: "same-origin",
    headers: csrf ? { "X-CSRF-Token": csrf } : {},
  });
  if (!response.ok) throw new ApiError(response.status, "The plant could not be removed.");
}

export function snoozeAction(actionId: string, hours: number): Promise<CareAction> {
  return jsonMutation<CareAction>(`/api/v1/actions/${actionId}/snooze`, { hours });
}

export function completeAction(actionId: string): Promise<CareAction> {
  return jsonMutation<CareAction>(`/api/v1/actions/${actionId}/complete`);
}

export function undoAction(actionId: string): Promise<CareAction> {
  return jsonMutation<CareAction>(`/api/v1/actions/${actionId}/undo`);
}

export function simulateConfirmedWatering(plantId: string): Promise<Plant> {
  return jsonMutation<Plant>(`/api/v1/simulator/plants/${plantId}/confirmed-watering`);
}

export async function getActionHistory(signal?: AbortSignal): Promise<ActionHistoryResponse> {
  const response = await fetch(ingressRelative("/api/v1/actions/history"), {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) throw new ApiError(response.status, "Action history could not be loaded.");
  return (await response.json()) as ActionHistoryResponse;
}

export async function getHealth(): Promise<HealthResponse> {
  const response = await fetch(ingressRelative("/api/v1/health"), { headers: { Accept: "application/json" } });
  if (!response.ok) throw new ApiError(response.status, "Diagnostics are unavailable.");
  return (await response.json()) as HealthResponse;
}

export async function getSharing(): Promise<ChatGPTSharing> {
  const response = await fetch(ingressRelative("/api/v1/chatgpt/sharing"), { cache: "no-store" });
  if (!response.ok) throw new ApiError(response.status, "Could not check sharing.");
  return response.json();
}

export function saveSharing(revision: string, aliases: string[]): Promise<ChatGPTSharing> {
  return jsonMutation("/api/v1/chatgpt/sharing", { revision, aliases });
}
