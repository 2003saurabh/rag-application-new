const API_BASE_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000';

let getAccessTokenFn: (() => string | null) | null = null;
let onUnauthorizedFn: (() => void) | null = null;

export function configureApiClient(opts: {
  getAccessToken: () => string | null;
  onUnauthorized: () => void;
}): void {
  getAccessTokenFn = opts.getAccessToken;
  onUnauthorizedFn = opts.onUnauthorized;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);

  if (!headers.has('Content-Type') && options.body) {
    headers.set('Content-Type', 'application/json');
  }

  const token = getAccessTokenFn?.();
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (response.status === 401) {
    onUnauthorizedFn?.();
    throw new ApiError(401, 'Unauthorized');
  }

  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(response.status, body?.detail?.message ?? response.statusText, body);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json();
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public body?: unknown
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export const apiClient = {
  get: <T>(path: string) => request<T>(path, { method: 'GET' }),

  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: 'POST',
      body: body != null ? JSON.stringify(body) : undefined,
    }),

  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),

  /** Returns an EventSource for SSE streaming endpoints. */
  sse(path: string): EventSource {
    const token = getAccessTokenFn?.();
    const url = new URL(`${API_BASE_URL}${path}`);
    if (token) {
      url.searchParams.set('token', token);
    }
    return new EventSource(url.toString());
  },
};

export { API_BASE_URL };
