import React from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { AdminPage } from './AdminPage';

/* ------------------------------------------------------------------ */
/*  Mock apiClient                                                    */
/* ------------------------------------------------------------------ */

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockDelete = vi.fn();

vi.mock('../api/client', () => ({
  apiClient: {
    get: (...args: unknown[]) => mockGet(...args),
    post: (...args: unknown[]) => mockPost(...args),
    delete: (...args: unknown[]) => mockDelete(...args),
  },
}));

function renderAdmin() {
  return render(
    <MemoryRouter initialEntries={['/admin']}>
      <AdminPage />
    </MemoryRouter>,
  );
}

const sampleDocs = [
  {
    document_id: 'doc-1',
    filename: 'report.pdf',
    chunk_count: 42,
    uploaded_at: '2024-06-01T10:00:00Z',
    status: 'completed',
  },
  {
    document_id: 'doc-2',
    filename: 'manual.pdf',
    chunk_count: 10,
    uploaded_at: '2024-06-02T12:00:00Z',
    status: 'processing',
  },
];

describe('AdminPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGet.mockResolvedValue([]);
  });

  it('renders the admin panel heading and back link', async () => {
    renderAdmin();
    expect(screen.getByText('Admin Panel')).toBeInTheDocument();
    expect(screen.getByText('← Back to Chat')).toBeInTheDocument();
  });

  it('renders the ingest form with bucket and key inputs', async () => {
    renderAdmin();
    expect(screen.getByLabelText('S3 Bucket')).toBeInTheDocument();
    expect(screen.getByLabelText('S3 Key')).toBeInTheDocument();
    expect(screen.getByLabelText('Ingest Document')).toBeInTheDocument();
  });

  it('shows empty state when no documents exist', async () => {
    mockGet.mockResolvedValue([]);
    renderAdmin();
    await waitFor(() => {
      expect(screen.getByText('No documents indexed yet.')).toBeInTheDocument();
    });
  });

  it('displays document list with filenames and status', async () => {
    mockGet.mockResolvedValue(sampleDocs);
    renderAdmin();
    await waitFor(() => {
      expect(screen.getByText('report.pdf')).toBeInTheDocument();
      expect(screen.getByText('manual.pdf')).toBeInTheDocument();
      expect(screen.getByText('completed')).toBeInTheDocument();
      expect(screen.getByText('processing')).toBeInTheDocument();
      expect(screen.getByText('42')).toBeInTheDocument();
    });
  });

  it('disables submit button when inputs are empty', () => {
    renderAdmin();
    const btn = screen.getByLabelText('Ingest Document');
    expect(btn).toBeDisabled();
  });

  it('enables submit button when both inputs are filled', async () => {
    renderAdmin();
    fireEvent.change(screen.getByLabelText('S3 Bucket'), { target: { value: 'my-bucket' } });
    fireEvent.change(screen.getByLabelText('S3 Key'), { target: { value: 'docs/file.pdf' } });
    expect(screen.getByLabelText('Ingest Document')).not.toBeDisabled();
  });

  it('shows success feedback after successful ingestion', async () => {
    mockGet.mockResolvedValue([]);
    mockPost.mockResolvedValue({
      document_id: 'doc-new',
      filename: 'new.pdf',
      chunk_count: 15,
      status: 'completed',
    });

    renderAdmin();
    fireEvent.change(screen.getByLabelText('S3 Bucket'), { target: { value: 'bucket' } });
    fireEvent.change(screen.getByLabelText('S3 Key'), { target: { value: 'new.pdf' } });
    fireEvent.click(screen.getByLabelText('Ingest Document'));

    await waitFor(() => {
      expect(screen.getByText(/ingested successfully/i)).toBeInTheDocument();
      expect(screen.getByText(/15 chunks indexed/i)).toBeInTheDocument();
    });
  });

  it('shows error feedback when ingestion fails', async () => {
    mockGet.mockResolvedValue([]);
    mockPost.mockRejectedValue(new Error('S3 object not found'));

    renderAdmin();
    fireEvent.change(screen.getByLabelText('S3 Bucket'), { target: { value: 'bucket' } });
    fireEvent.change(screen.getByLabelText('S3 Key'), { target: { value: 'missing.pdf' } });
    fireEvent.click(screen.getByLabelText('Ingest Document'));

    await waitFor(() => {
      expect(screen.getByText('S3 object not found')).toBeInTheDocument();
    });
  });

  it('deletes a document and removes it from the list', async () => {
    mockGet.mockResolvedValue(sampleDocs);
    mockDelete.mockResolvedValue(undefined);

    renderAdmin();
    await waitFor(() => {
      expect(screen.getByText('report.pdf')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByLabelText('Delete report.pdf'));

    await waitFor(() => {
      expect(mockDelete).toHaveBeenCalledWith('/api/admin/documents/doc-1');
      expect(screen.queryByText('report.pdf')).not.toBeInTheDocument();
      expect(screen.getByText('Document deleted successfully.')).toBeInTheDocument();
    });
  });

  it('shows error feedback when delete fails', async () => {
    mockGet.mockResolvedValue(sampleDocs);
    mockDelete.mockRejectedValue(new Error('Delete failed'));

    renderAdmin();
    await waitFor(() => {
      expect(screen.getByText('report.pdf')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByLabelText('Delete report.pdf'));

    await waitFor(() => {
      expect(screen.getByText('Delete failed')).toBeInTheDocument();
    });
  });

  it('shows processing indicator during ingestion', async () => {
    mockGet.mockResolvedValue([]);
    // Make the post hang so we can observe the processing state
    mockPost.mockReturnValue(new Promise(() => {}));

    renderAdmin();
    fireEvent.change(screen.getByLabelText('S3 Bucket'), { target: { value: 'bucket' } });
    fireEvent.change(screen.getByLabelText('S3 Key'), { target: { value: 'doc.pdf' } });
    fireEvent.click(screen.getByLabelText('Ingest Document'));

    await waitFor(() => {
      expect(screen.getByText('Processing document…')).toBeInTheDocument();
      expect(screen.getByText('Ingesting…')).toBeInTheDocument();
    });
  });
});
