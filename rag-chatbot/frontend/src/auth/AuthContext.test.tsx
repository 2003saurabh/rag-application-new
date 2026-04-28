import { describe, it, expect } from 'vitest';
import { decodeJwtPayload, isTokenExpired, extractUser } from './AuthContext';

// Helper: create a fake JWT with given payload
function fakeJwt(payload: Record<string, unknown>): string {
  const header = btoa(JSON.stringify({ alg: 'RS256', typ: 'JWT' }));
  const body = btoa(JSON.stringify(payload));
  return `${header}.${body}.fake-signature`;
}

describe('decodeJwtPayload', () => {
  it('decodes a valid JWT payload', () => {
    const payload = { sub: 'user-123', email: 'test@example.com' };
    const token = fakeJwt(payload);
    const decoded = decodeJwtPayload(token);
    expect(decoded.sub).toBe('user-123');
    expect(decoded.email).toBe('test@example.com');
  });
});

describe('isTokenExpired', () => {
  it('returns false for a token expiring in the future', () => {
    const futureExp = Math.floor(Date.now() / 1000) + 3600;
    const token = fakeJwt({ sub: 'u1', exp: futureExp });
    expect(isTokenExpired(token)).toBe(false);
  });

  it('returns true for an expired token', () => {
    const pastExp = Math.floor(Date.now() / 1000) - 3600;
    const token = fakeJwt({ sub: 'u1', exp: pastExp });
    expect(isTokenExpired(token)).toBe(true);
  });

  it('returns true for a malformed token', () => {
    expect(isTokenExpired('not-a-jwt')).toBe(true);
  });
});

describe('extractUser', () => {
  it('extracts user info from id token', () => {
    const token = fakeJwt({
      sub: 'user-456',
      email: 'admin@example.com',
      'cognito:groups': ['admin', 'users'],
    });
    const user = extractUser(token);
    expect(user.userId).toBe('user-456');
    expect(user.email).toBe('admin@example.com');
    expect(user.groups).toEqual(['admin', 'users']);
  });

  it('defaults groups to empty array when missing', () => {
    const token = fakeJwt({ sub: 'user-789' });
    const user = extractUser(token);
    expect(user.groups).toEqual([]);
    expect(user.email).toBe('');
  });
});
