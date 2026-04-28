import React, { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import { apiClient } from '../api/client';
import type { DocumentInfo } from '../types';

/* ------------------------------------------------------------------ */
/*  Types                                                             */
/* ------------------------------------------------------------------ */

interface DocumentIngestResponse {
  document_id: string;
  filename: string;
  chunk_count: number;
  status: string;
}

/* ------------------------------------------------------------------ */
/*  Styles                                                            */
/* ------------------------------------------------------------------ */

const pageStyle: React.CSSProperties = {
  maxWidth: 900,
  margin: '0 auto',
  padding: '32px 24px',
  fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
};

const headerStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  marginBottom: 32,
};

const h1Style: React.CSSProperties = {
  fontSize: 24,
  fontWeight: 700,
  color: '#1a202c',
  margin: 0,
};

const backLinkStyle: React.CSSProperties = {
  fontSize: 14,
  color: '#3182ce',
  textDecoration: 'none',
};

const sectionStyle: React.CSSProperties = {
  marginBottom: 32,
  padding: 24,
  backgroundColor: '#fff',
  border: '1px solid #e2e8f0',
  borderRadius: 8,
};

const sectionTitleStyle: React.CSSProperties = {
  fontSize: 16,
  fontWeight: 600,
  color: '#2d3748',
  marginTop: 0,
  marginBottom: 16,
};

const labelStyle: React.CSSProperties = {
  display: 'block',
  fontSize: 13,
  fontWeight: 500,
  color: '#4a5568',
  marginBottom: 4,
};

const inputStyle: React.CSSProperties = {
  width: '100%',
  padding: '8px 12px',
  fontSize: 14,
  border: '1px solid #cbd5e0',
  borderRadius: 6,
  boxSizing: 'border-box',
  outline: 'none',
};

const submitBtnStyle: React.CSSProperties = {
  padding: '8px 20px',
  fontSize: 14,
  fontWeight: 500,
  color: '#fff',
  backgroundColor: '#3182ce',
  border: 'none',
  borderRadius: 6,
  cursor: 'pointer',
};

const submitBtnDisabledStyle: React.CSSProperties = {
  ...submitBtnStyle,
  backgroundColor: '#a0aec0',
  cursor: 'not-allowed',
};

const deleteBtnStyle: React.CSSProperties = {
  padding: '4px 12px',
  fontSize: 12,
  color: '#c53030',
  backgroundColor: '#fff5f5',
  border: '1px solid #feb2b2',
  borderRadius: 4,
  cursor: 'pointer',
};

const tableStyle: React.CSSProperties = {
  width: '100%',
  borderCollapse: 'collapse',
  fontSize: 14,
};

const thStyle: React.CSSProperties = {
  textAlign: 'left',
  padding: '8px 12px',
  borderBottom: '2px solid #e2e8f0',
  color: '#4a5568',
  fontWeight: 600,
  fontSize: 13,
};

const tdStyle: React.CSSProperties = {
  padding: '10px 12px',
  borderBottom: '1px solid #edf2f7',
  color: '#2d3748',
};

const feedbackBaseStyle: React.CSSProperties = {
  padding: '10px 14px',
  borderRadius: 6,
  fontSize: 13,
  marginTop: 12,
};

const successStyle: React.CSSProperties = {
  ...feedbackBaseStyle,
  backgroundColor: '#c6f6d5',
  color: '#276749',
};

const errorFeedbackStyle: React.CSSProperties = {
  ...feedbackBaseStyle,
  backgroundColor: '#fed7d7',
  color: '#c53030',
};

const progressStyle: React.CSSProperties = {
  ...feedbackBaseStyle,
  backgroundColor: '#bee3f8',
  color: '#2a4365',
  display: 'flex',
  alignItems: 'center',
  gap: 8,
};

const statusBadge = (status: string): React.CSSProperties => {
  const colors: Record<string, { bg: string; fg: string }> = {
    completed: { bg: '#c6f6d5', fg: '#276749' },
    processing: { bg: '#bee3f8', fg: '#2a4365' },
    failed: { bg: '#fed7d7', fg: '#c53030' },
  };
  const c = colors[status] ?? { bg: '#edf2f7', fg: '#4a5568' };
  return {
    display: 'inline-block',
    padding: '2px 8px',
    borderRadius: 10,
    fontSize: 12,
    fontWeight: 500,
    backgroundColor: c.bg,
    color: c.fg,
  };
};

/* ------------------------------------------------------------------ */
/*  AdminPage Component                                               */
/* ------------------------------------------------------------------ */

export const AdminPage: React.FC = () => {
  const [s3Bucket, setS3Bucket] = useState('');
  const [s3Key, setS3Key] = useState('');
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [ingesting, setIngesting] = useState(false);
  const [feedback, setFeedback] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  /* ---------- Fetch documents ---------- */
  const fetchDocuments = useCallback(async () => {
    try {
      setLoadingDocs(true);
      const data = await apiClient.get<DocumentInfo[]>('/api/admin/documents');
      setDocuments(data);
    } catch {
      setFeedback({ type: 'error', message: 'Failed to load documents' });
    } finally {
      setLoadingDocs(false);
    }
  }, []);

  useEffect(() => {
    fetchDocuments();
  }, [fetchDocuments]);

  /* ---------- Ingest document ---------- */
  const handleIngest = useCallback(async (e: React.FormEvent) => {
    e.preventDefault();
    if (!s3Bucket.trim() || !s3Key.trim()) return;

    setIngesting(true);
    setFeedback(null);

    try {
      const result = await apiClient.post<DocumentIngestResponse>('/api/admin/documents', {
        s3_bucket: s3Bucket.trim(),
        s3_key: s3Key.trim(),
      });
      setFeedback({
        type: 'success',
        message: `Document "${result.filename}" ingested successfully — ${result.chunk_count} chunks indexed.`,
      });
      setS3Bucket('');
      setS3Key('');
      await fetchDocuments();
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Document ingestion failed';
      setFeedback({ type: 'error', message });
    } finally {
      setIngesting(false);
    }
  }, [s3Bucket, s3Key, fetchDocuments]);

  /* ---------- Delete document ---------- */
  const handleDelete = useCallback(async (documentId: string) => {
    setDeletingId(documentId);
    setFeedback(null);

    try {
      await apiClient.delete(`/api/admin/documents/${documentId}`);
      setDocuments((prev) => prev.filter((d) => d.document_id !== documentId));
      setFeedback({ type: 'success', message: 'Document deleted successfully.' });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Failed to delete document';
      setFeedback({ type: 'error', message });
    } finally {
      setDeletingId(null);
    }
  }, []);

  const canSubmit = s3Bucket.trim() !== '' && s3Key.trim() !== '' && !ingesting;

  return (
    <div style={pageStyle}>
      {/* Header */}
      <div style={headerStyle}>
        <h1 style={h1Style}>Admin Panel</h1>
        <Link to="/chat" style={backLinkStyle}>← Back to Chat</Link>
      </div>

      {/* Ingest Form */}
      <div style={sectionStyle}>
        <h2 style={sectionTitleStyle}>Ingest Document from S3</h2>
        <form onSubmit={handleIngest}>
          <div style={{ display: 'flex', gap: 16, marginBottom: 12 }}>
            <div style={{ flex: 1 }}>
              <label htmlFor="s3-bucket" style={labelStyle}>S3 Bucket</label>
              <input
                id="s3-bucket"
                type="text"
                placeholder="my-documents-bucket"
                value={s3Bucket}
                onChange={(e) => setS3Bucket(e.target.value)}
                style={inputStyle}
                disabled={ingesting}
                aria-label="S3 Bucket"
              />
            </div>
            <div style={{ flex: 2 }}>
              <label htmlFor="s3-key" style={labelStyle}>S3 Key</label>
              <input
                id="s3-key"
                type="text"
                placeholder="path/to/document.pdf"
                value={s3Key}
                onChange={(e) => setS3Key(e.target.value)}
                style={inputStyle}
                disabled={ingesting}
                aria-label="S3 Key"
              />
            </div>
          </div>
          <button
            type="submit"
            style={canSubmit ? submitBtnStyle : submitBtnDisabledStyle}
            disabled={!canSubmit}
            aria-label="Ingest Document"
          >
            {ingesting ? 'Ingesting…' : 'Ingest Document'}
          </button>
        </form>

        {/* Processing indicator */}
        {ingesting && (
          <div style={progressStyle} role="status" aria-label="Processing document">
            <span aria-hidden="true" style={{ display: 'inline-block', animation: 'spin 1s linear infinite', width: 16, height: 16, border: '2px solid #3182ce', borderTopColor: 'transparent', borderRadius: '50%' }} />
            Processing document…
          </div>
        )}

        {/* Feedback */}
        {feedback && (
          <div
            style={feedback.type === 'success' ? successStyle : errorFeedbackStyle}
            role={feedback.type === 'error' ? 'alert' : 'status'}
            aria-label={feedback.type === 'success' ? 'Success message' : 'Error message'}
          >
            {feedback.message}
          </div>
        )}
      </div>

      {/* Document List */}
      <div style={sectionStyle}>
        <h2 style={sectionTitleStyle}>Indexed Documents</h2>
        {loadingDocs ? (
          <p style={{ color: '#a0aec0', fontSize: 14 }}>Loading documents…</p>
        ) : documents.length === 0 ? (
          <p style={{ color: '#a0aec0', fontSize: 14 }}>No documents indexed yet.</p>
        ) : (
          <table style={tableStyle} aria-label="Indexed documents">
            <thead>
              <tr>
                <th style={thStyle}>Filename</th>
                <th style={thStyle}>Chunks</th>
                <th style={thStyle}>Uploaded</th>
                <th style={thStyle}>Status</th>
                <th style={thStyle}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <tr key={doc.document_id}>
                  <td style={tdStyle}>{doc.filename}</td>
                  <td style={tdStyle}>{doc.chunk_count}</td>
                  <td style={tdStyle}>{new Date(doc.uploaded_at).toLocaleString()}</td>
                  <td style={tdStyle}>
                    <span style={statusBadge(doc.status)}>{doc.status}</span>
                  </td>
                  <td style={tdStyle}>
                    <button
                      onClick={() => handleDelete(doc.document_id)}
                      disabled={deletingId === doc.document_id}
                      style={deleteBtnStyle}
                      aria-label={`Delete ${doc.filename}`}
                    >
                      {deletingId === doc.document_id ? 'Deleting…' : 'Delete'}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
