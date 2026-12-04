import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { trackEvent } from "./analytics";
import {
  createUploadUrl,
  deleteNote,
  fetchNotes,
  getDownloadUrl,
  NoteItem,
  updateNote,
  uploadPdfToS3,
} from "./api";
import { AuthSession, restoreSession, signIn, signOut } from "./auth";
import { config } from "./config";

const MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024;

function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatDate(iso?: string | null): string {
  if (!iso) return "—";
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(iso));
  } catch {
    return iso;
  }
}

export default function App(): React.ReactElement {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

  const [notes, setNotes] = useState<NoteItem[]>([]);
  const [notesLoading, setNotesLoading] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);

  // Upload form
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [course, setCourse] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadStep, setUploadStep] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Search & filter
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCourse, setSelectedCourse] = useState("ALL");

  // Inline edit state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editCourse, setEditCourse] = useState("");

  useEffect(() => {
    restoreSession()
      .then((restored) => setSession(restored))
      .catch((err: unknown) => {
        setAuthError(err instanceof Error ? err.message : "Failed to initialize sign-in.");
      })
      .finally(() => setAuthLoading(false));
  }, []);

  const loadNotes = useCallback(async (silent = false) => {
    if (!silent) setNotesLoading(true);
    try {
      const data = await fetchNotes();
      setNotes(data);
      setErrorBanner(null);
    } catch (err: unknown) {
      if (!silent) {
        setErrorBanner(err instanceof Error ? err.message : "Could not load notes.");
      }
    } finally {
      if (!silent) setNotesLoading(false);
    }
  }, []);

  useEffect(() => {
    if (session) {
      void loadNotes();
    } else {
      setNotes([]);
    }
  }, [session, loadNotes]);

  // Auto-poll while any note is being processed by AWS Lambda
  const hasProcessingNotes = useMemo(
    () => notes.some((note) => note.status === "processing"),
    [notes]
  );

  useEffect(() => {
    if (!session || !hasProcessingNotes) return;
    const timer = window.setInterval(() => {
      void loadNotes(true);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [session, hasProcessingNotes, loadNotes]);

  const handleSignIn = async () => {
    setAuthError(null);
    try {
      const next = await signIn();
      setSession(next);
      trackEvent("sign_in", { method: "microsoft_entra_id" });
    } catch (err: unknown) {
      setAuthError(err instanceof Error ? err.message : "Sign-in cancelled or failed.");
    }
  };

  const handleSignOut = async () => {
    try {
      await signOut();
    } finally {
      setSession(null);
      setNotes([]);
    }
  };

  const handleFileChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] || null;
    setErrorBanner(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setErrorBanner("Only PDF files (.pdf) are accepted.");
      event.target.value = "";
      return;
    }
    if (file.size > MAX_FILE_SIZE_BYTES) {
      setErrorBanner("File is larger than the 20 MB limit.");
      event.target.value = "";
      return;
    }
    setSelectedFile(file);
    if (!title.trim()) {
      setTitle(file.name.replace(/\.pdf$/i, ""));
    }
  };

  const handleUpload = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selectedFile) {
      setErrorBanner("Please choose a PDF file to upload.");
      return;
    }

    setUploading(true);
    setErrorBanner(null);
    setStatusBanner(null);

    try {
      setUploadStep("1/2 Requesting AWS S3 presigned URL from Azure API...");
      const cleanCourse = course.trim() || "General";
      const { note, upload_url } = await createUploadUrl({
        filename: selectedFile.name,
        title: title.trim() || undefined,
        course: cleanCourse,
        file_size_bytes: selectedFile.size,
      });

      setUploadStep("2/2 Uploading PDF directly to private AWS S3 bucket...");
      await uploadPdfToS3(upload_url, selectedFile);

      trackEvent("upload_note", {
        course: cleanCourse,
        file_size_kb: Math.round(selectedFile.size / 1024),
      });

      setNotes((prev) => [note, ...prev]);
      setSelectedFile(null);
      setTitle("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      setStatusBanner(
        `"${note.title}" uploaded to AWS S3. AWS Lambda is now inspecting the PDF page count and size...`
      );
    } catch (err: unknown) {
      setErrorBanner(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
      setUploadStep(null);
    }
  };

  const handleOpenNote = async (note: NoteItem) => {
    try {
      const { download_url } = await getDownloadUrl(note.note_id);
      trackEvent("download_note", {
        course: note.course,
        page_count: note.page_count ?? 0,
      });
      window.open(download_url, "_blank", "noopener,noreferrer");
    } catch (err: unknown) {
      setErrorBanner(err instanceof Error ? err.message : "Could not generate download link.");
    }
  };

  const handleDeleteNote = async (note: NoteItem) => {
    if (!window.confirm(`Delete "${note.title}" from S3 and DynamoDB?`)) return;
    try {
      await deleteNote(note.note_id);
      setNotes((prev) => prev.filter((item) => item.note_id !== note.note_id));
      trackEvent("delete_note", { course: note.course });
      setStatusBanner(`Deleted "${note.title}".`);
    } catch (err: unknown) {
      setErrorBanner(err instanceof Error ? err.message : "Could not delete note.");
    }
  };

  const startEdit = (note: NoteItem) => {
    setEditingId(note.note_id);
    setEditTitle(note.title);
    setEditCourse(note.course);
  };

  const handleSaveEdit = async (noteId: string) => {
    try {
      const updated = await updateNote(noteId, {
        title: editTitle.trim(),
        course: editCourse.trim() || "General",
      });
      setNotes((prev) => prev.map((n) => (n.note_id === noteId ? updated : n)));
      trackEvent("edit_note", { course: updated.course });
      setEditingId(null);
    } catch (err: unknown) {
      setErrorBanner(err instanceof Error ? err.message : "Could not update note.");
    }
  };

  const courses = useMemo(() => {
    const unique = Array.from(new Set(notes.map((n) => n.course))).sort();
    return ["ALL", ...unique];
  }, [notes]);

  const filteredNotes = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return notes.filter((note) => {
      if (selectedCourse !== "ALL" && note.course !== selectedCourse) return false;
      if (!q) return true;
      return (
        note.title.toLowerCase().includes(q) ||
        note.course.toLowerCase().includes(q) ||
        note.filename.toLowerCase().includes(q)
      );
    });
  }, [notes, searchQuery, selectedCourse]);

  const stats = useMemo(() => {
    const totalPages = notes.reduce((acc, n) => acc + (n.page_count ?? 0), 0);
    const totalBytes = notes.reduce((acc, n) => acc + (n.file_size_bytes ?? 0), 0);
    const readyCount = notes.filter((n) => n.status === "ready").length;
    return { totalNotes: notes.length, totalPages, totalBytes, readyCount };
  }, [notes]);

  if (authLoading) {
    return (
      <div className="centered-shell">
        <div className="loader" />
        <p className="muted">Initializing Microsoft Entra ID session...</p>
      </div>
    );
  }

  if (!session) {
    return (
      <div className="centered-shell">
        <div className="login-card">
          <div className="brand-pill">Multi-Cloud • Azure + AWS</div>
          <h1>NotArşiv</h1>
          <p className="subtitle">
            Personal PDF lecture notes archive. Sign in with your Microsoft account to
            upload PDFs, inspect page counts via AWS Lambda, and organize notes by course.
          </p>

          <div className="arch-chips">
            <span>Azure Static Web Apps</span>
            <span>Azure Container Apps</span>
            <span>Microsoft Entra ID</span>
            <span>Azure Key Vault</span>
            <span>AWS S3 (Private)</span>
            <span>AWS Lambda</span>
            <span>AWS DynamoDB</span>
          </div>

          {authError && <div className="alert alert-error">{authError}</div>}

          <button className="btn btn-primary btn-lg" onClick={handleSignIn}>
            Sign in with Microsoft
          </button>

          <p className="tiny-hint">
            Authenticated via Microsoft Entra ID • Analytics via Google Analytics 4
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <span className="logo">NotArşiv</span>
          <span className="env-pill">
            {session.mode === "dev" ? "Local Dev Mode" : "Azure + AWS"}
          </span>
        </div>
        <div className="topbar-right">
          <div className="user-info">
            <strong>{session.account.name}</strong>
            <span>{session.account.email}</span>
          </div>
          {session.mode === "entra" && (
            <button className="btn btn-ghost" onClick={handleSignOut}>
              Sign out
            </button>
          )}
        </div>
      </header>

      <main className="container">
        <section className="stats-grid">
          <div className="stat-card">
            <span className="stat-label">Total Notes</span>
            <strong className="stat-value">{stats.totalNotes}</strong>
            <span className="stat-sub">{stats.readyCount} inspected by Lambda</span>
          </div>
          <div className="stat-card">
            <span className="stat-label">Total Pages</span>
            <strong className="stat-value">{stats.totalPages}</strong>
            <span className="stat-sub">Counted on S3 upload event</span>
          </div>
          <div className="stat-card">
            <span className="stat-label">Storage Used</span>
            <strong className="stat-value">{formatBytes(stats.totalBytes)}</strong>
            <span className="stat-sub">Private AWS S3 bucket</span>
          </div>
          <div className="stat-card">
            <span className="stat-label">Telemetry</span>
            <strong className="stat-value">
              {config.ga4MeasurementId ? "GA4 Active" : "GA4 Ready"}
            </strong>
            <span className="stat-sub">Custom upload &amp; download events</span>
          </div>
        </section>

        {errorBanner && <div className="alert alert-error">{errorBanner}</div>}
        {statusBanner && <div className="alert alert-success">{statusBanner}</div>}

        <section className="card upload-card">
          <div className="card-header">
            <h2>Upload Lecture Note (PDF)</h2>
            <span className="muted">Max 20 MB • Triggers AWS Lambda automatically</span>
          </div>
          <form className="upload-form" onSubmit={handleUpload}>
            <div className="form-row">
              <label className="field">
                <span>Course Code / Tag</span>
                <input
                  type="text"
                  placeholder="e.g. CSE-442 Cloud Computing"
                  value={course}
                  onChange={(e) => setCourse(e.target.value)}
                  maxLength={80}
                />
              </label>
              <label className="field">
                <span>Note Title (optional)</span>
                <input
                  type="text"
                  placeholder="Defaults to PDF filename"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  maxLength={200}
                />
              </label>
            </div>

            <div className="file-row">
              <input
                ref={fileInputRef}
                type="file"
                accept="application/pdf,.pdf"
                onChange={handleFileChange}
                disabled={uploading}
              />
              <button
                type="submit"
                className="btn btn-primary"
                disabled={uploading || !selectedFile}
              >
                {uploading ? "Uploading..." : "Upload PDF"}
              </button>
            </div>
            {uploadStep && <p className="upload-step">{uploadStep}</p>}
          </form>
        </section>

        <section className="card">
          <div className="card-header notes-header">
            <h2>My Notes Archive ({filteredNotes.length})</h2>
            <div className="filters">
              <input
                type="search"
                placeholder="Search title, course, filename..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              <select
                value={selectedCourse}
                onChange={(e) => setSelectedCourse(e.target.value)}
              >
                {courses.map((c) => (
                  <option key={c} value={c}>
                    {c === "ALL" ? "All Courses" : c}
                  </option>
                ))}
              </select>
              <button
                className="btn btn-ghost"
                onClick={() => void loadNotes()}
                disabled={notesLoading}
              >
                Refresh
              </button>
            </div>
          </div>

          {notesLoading && notes.length === 0 ? (
            <p className="empty-state">Loading notes from AWS DynamoDB...</p>
          ) : filteredNotes.length === 0 ? (
            <p className="empty-state">
              No lecture notes yet. Upload your first PDF above to trigger the Azure → AWS
              pipeline!
            </p>
          ) : (
            <div className="notes-list">
              {filteredNotes.map((note) => {
                const isEditing = editingId === note.note_id;
                return (
                  <article key={note.note_id} className="note-row">
                    <div className="note-main">
                      {isEditing ? (
                        <div className="inline-edit">
                          <input
                            type="text"
                            value={editTitle}
                            onChange={(e) => setEditTitle(e.target.value)}
                            placeholder="Title"
                          />
                          <input
                            type="text"
                            value={editCourse}
                            onChange={(e) => setEditCourse(e.target.value)}
                            placeholder="Course"
                          />
                          <button
                            className="btn btn-primary btn-sm"
                            onClick={() => void handleSaveEdit(note.note_id)}
                          >
                            Save
                          </button>
                          <button
                            className="btn btn-ghost btn-sm"
                            onClick={() => setEditingId(null)}
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <>
                          <div className="note-title-line">
                            <h3>{note.title}</h3>
                            <span className="course-badge">{note.course}</span>
                            <span className={`status-badge status-${note.status}`}>
                              {note.status === "processing"
                                ? "Processing (Lambda)..."
                                : note.status === "ready"
                                  ? "Ready"
                                  : "Error"}
                            </span>
                          </div>
                          <div className="note-meta">
                            <span>{note.filename}</span>
                            <span>•</span>
                            <span>
                              {note.page_count != null
                                ? `${note.page_count} ${note.page_count === 1 ? "page" : "pages"}`
                                : "Counting pages..."}
                            </span>
                            <span>•</span>
                            <span>{formatBytes(note.file_size_bytes)}</span>
                            <span>•</span>
                            <span>{formatDate(note.created_at)}</span>
                          </div>
                          {note.error_message && (
                            <p className="note-error">Lambda error: {note.error_message}</p>
                          )}
                        </>
                      )}
                    </div>

                    {!isEditing && (
                      <div className="note-actions">
                        <button
                          className="btn btn-secondary btn-sm"
                          onClick={() => void handleOpenNote(note)}
                        >
                          Open PDF
                        </button>
                        <button
                          className="btn btn-ghost btn-sm"
                          onClick={() => startEdit(note)}
                        >
                          Edit
                        </button>
                        <button
                          className="btn btn-danger btn-sm"
                          onClick={() => void handleDeleteNote(note)}
                        >
                          Delete
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
