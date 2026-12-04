import { getAccessToken } from "./auth";
import { config } from "./config";

export interface NoteItem {
  user_id: string;
  note_id: string;
  title: string;
  course: string;
  filename: string;
  s3_key: string;
  status: "processing" | "ready" | "error";
  page_count?: number | null;
  file_size_bytes?: number | null;
  sha256?: string | null;
  pdf_title?: string | null;
  error_message?: string | null;
  created_at: string;
  updated_at: string;
  processed_at?: string | null;
}

export interface CreateUploadResponse {
  note: NoteItem;
  upload_url: string;
  expires_in: number;
}

export interface DownloadUrlResponse {
  note_id: string;
  download_url: string;
  expires_in: number;
}

async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getAccessToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${config.apiBaseUrl}${path}`, {
    ...init,
    headers,
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data.detail) {
        detail = data.detail;
      }
    } catch {
      // ignore non-json body
    }
    throw new Error(detail);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export function fetchNotes(): Promise<NoteItem[]> {
  return apiRequest<NoteItem[]>("/api/notes");
}

export function createUploadUrl(payload: {
  filename: string;
  title?: string;
  course: string;
  file_size_bytes: number;
}): Promise<CreateUploadResponse> {
  return apiRequest<CreateUploadResponse>("/api/notes/upload-url", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function uploadPdfToS3(uploadUrl: string, file: File): Promise<void> {
  const response = await fetch(uploadUrl, {
    method: "PUT",
    headers: {
      "Content-Type": "application/pdf",
    },
    body: file,
  });
  if (!response.ok) {
    throw new Error(`S3 upload failed (${response.status}).`);
  }
}

export function updateNote(
  noteId: string,
  payload: { title?: string; course?: string }
): Promise<NoteItem> {
  return apiRequest<NoteItem>(`/api/notes/${encodeURIComponent(noteId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function getDownloadUrl(noteId: string): Promise<DownloadUrlResponse> {
  return apiRequest<DownloadUrlResponse>(
    `/api/notes/${encodeURIComponent(noteId)}/download-url`
  );
}

export function deleteNote(noteId: string): Promise<void> {
  return apiRequest<void>(`/api/notes/${encodeURIComponent(noteId)}`, {
    method: "DELETE",
  });
}
