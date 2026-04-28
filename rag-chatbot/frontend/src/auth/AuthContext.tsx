import React, { createContext, useContext, useState, useEffect, useCallback, useMemo } from 'react';
import {
  CognitoUserPool,
  CognitoUser,
  AuthenticationDetails,
  CognitoUserSession,
} from 'amazon-cognito-identity-js';
import type { AuthTokens, AuthUser, DecodedJWT } from '../types';

const COGNITO_USER_POOL_ID = import.meta.env.VITE_COGNITO_USER_POOL_ID ?? '';
const COGNITO_CLIENT_ID = import.meta.env.VITE_COGNITO_CLIENT_ID ?? '';

let _userPool: CognitoUserPool | null = null;

function getUserPool(): CognitoUserPool {
  if (!_userPool) {
    _userPool = new CognitoUserPool({
      UserPoolId: COGNITO_USER_POOL_ID,
      ClientId: COGNITO_CLIENT_ID,
    });
  }
  return _userPool;
}

function decodeJwtPayload(token: string): DecodedJWT {
  const base64Url = token.split('.')[1];
  const base64 = base64Url.replace(/-/g, '+').replace(/_/g, '/');
  const json = decodeURIComponent(
    atob(base64)
      .split('')
      .map((c) => '%' + ('00' + c.charCodeAt(0).toString(16)).slice(-2))
      .join('')
  );
  return JSON.parse(json);
}

function isTokenExpired(token: string): boolean {
  try {
    const decoded = decodeJwtPayload(token);
    return Date.now() >= decoded.exp * 1000;
  } catch {
    return true;
  }
}

function extractUser(idToken: string): AuthUser {
  const decoded = decodeJwtPayload(idToken);
  return {
    userId: decoded.sub,
    email: decoded.email ?? '',
    groups: decoded['cognito:groups'] ?? [],
  };
}

interface AuthContextValue {
  tokens: AuthTokens | null;
  user: AuthUser | null;
  isAuthenticated: boolean;
  isAdmin: boolean;
  isLoading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
  refreshSession: () => Promise<void>;
  getAccessToken: () => string | null;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const TOKEN_STORAGE_KEY = 'rag_chatbot_tokens';

function loadStoredTokens(): AuthTokens | null {
  try {
    const raw = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!raw) return null;
    const tokens: AuthTokens = JSON.parse(raw);
    if (isTokenExpired(tokens.idToken) && isTokenExpired(tokens.accessToken)) {
      return tokens; // still return — we'll try refresh
    }
    return tokens;
  } catch {
    return null;
  }
}

function storeTokens(tokens: AuthTokens): void {
  localStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify(tokens));
}

function clearStoredTokens(): void {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
}

function extractTokensFromSession(session: CognitoUserSession): AuthTokens {
  return {
    accessToken: session.getAccessToken().getJwtToken(),
    idToken: session.getIdToken().getJwtToken(),
    refreshToken: session.getRefreshToken().getToken(),
  };
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [tokens, setTokens] = useState<AuthTokens | null>(null);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const updateAuth = useCallback((newTokens: AuthTokens | null) => {
    setTokens(newTokens);
    if (newTokens && !isTokenExpired(newTokens.idToken)) {
      setUser(extractUser(newTokens.idToken));
      storeTokens(newTokens);
    } else {
      setUser(null);
      clearStoredTokens();
    }
  }, []);

  const refreshSession = useCallback((): Promise<void> => {
    return new Promise((resolve, reject) => {
      const cognitoUser = getUserPool().getCurrentUser();
      if (!cognitoUser) {
        updateAuth(null);
        reject(new Error('No current user'));
        return;
      }
      cognitoUser.getSession((err: Error | null, session: CognitoUserSession | null) => {
        if (err || !session || !session.isValid()) {
          updateAuth(null);
          reject(err ?? new Error('Invalid session'));
          return;
        }
        const newTokens = extractTokensFromSession(session);
        updateAuth(newTokens);
        resolve();
      });
    });
  }, [updateAuth]);

  useEffect(() => {
    const stored = loadStoredTokens();
    if (stored && !isTokenExpired(stored.accessToken)) {
      updateAuth(stored);
      setIsLoading(false);
    } else if (stored) {
      refreshSession()
        .catch(() => updateAuth(null))
        .finally(() => setIsLoading(false));
    } else {
      setIsLoading(false);
    }
  }, [updateAuth, refreshSession]);

  const login = useCallback(
    (username: string, password: string): Promise<void> => {
      return new Promise((resolve, reject) => {
        const cognitoUser = new CognitoUser({ Username: username, Pool: getUserPool() });
        const authDetails = new AuthenticationDetails({ Username: username, Password: password });

        cognitoUser.authenticateUser(authDetails, {
          onSuccess: (session) => {
            const newTokens = extractTokensFromSession(session);
            updateAuth(newTokens);
            resolve();
          },
          onFailure: (err) => {
            reject(err);
          },
        });
      });
    },
    [updateAuth]
  );

  const logout = useCallback(() => {
    const cognitoUser = getUserPool().getCurrentUser();
    if (cognitoUser) {
      cognitoUser.signOut();
    }
    updateAuth(null);
  }, [updateAuth]);

  const getAccessToken = useCallback((): string | null => {
    if (!tokens) return null;
    if (isTokenExpired(tokens.accessToken)) return null;
    return tokens.accessToken;
  }, [tokens]);

  const isAuthenticated = !!user && !!tokens && !isTokenExpired(tokens.accessToken);
  const isAdmin = user?.groups.includes('admin') ?? false;

  const value = useMemo<AuthContextValue>(
    () => ({
      tokens,
      user,
      isAuthenticated,
      isAdmin,
      isLoading,
      login,
      logout,
      refreshSession,
      getAccessToken,
    }),
    [tokens, user, isAuthenticated, isAdmin, isLoading, login, logout, refreshSession, getAccessToken]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
};

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
}

export { decodeJwtPayload, isTokenExpired, extractUser };
