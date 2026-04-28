import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { configureApiClient, apiClient, ApiError } from './client';

const originalFetch = globalThis.fetch;

beforeEach(() => {
  configureApiClient({
    getAccessToken: () => 'test-token-123',
    onUnauthorized: vi.fn(),
  });
});

afterEach(() => {
  globalThis.fetch = originalFetch;
});

describe('apiClient', () => {
  it('attaches Authorization header to requests', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ data: 'ok' }),
    });

    await apiClient.get('/api/test');

    expect(globalThis.fetch).toHaveBeenCalledTimes(1);
    const [, options] = (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    const headers = options.headers as Headers;
    expect(headers.get('Authorization')).toBe('Bearer test-token-123');
  });

  it('throws ApiError on non-ok response', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      statusText: 'Internal Server Error',
      json: () => Promise.resolve({}),
    });

    await expect(apiClient.get('/api/fail')).rejects.toThrow(ApiError);
  });

  it('calls onUnauthorized on 401 response', async () => {
    const onUnauthorized = vi.fn();
    configureApiClient({
      getAccessToken: () => 'expired-token',
      onUnauthorized,
    });

    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 401,
      statusText: 'Unauthorized',
      json: () => Promise.resolve({}),
    });

    await expect(apiClient.get('/api/protected')).rejects.toThrow(ApiError);
    expect(onUnauthorized).toHaveBeenCalled();
  });

  it('sends JSON body on POST requests', async () => {
    globalThis.fetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: () => Promise.resolve({ id: '1' }),
    });

    await apiClient.post('/api/data', { message: 'hello' });

    const [, options] = (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(options.method).toBe('POST');
    expect(options.body).toBe(JSON.stringify({ message: 'hello' }));
    const headers = options.headers as Headers;
    expect(headers.get('Content-Type')).toBe('application/json');
  });
});
