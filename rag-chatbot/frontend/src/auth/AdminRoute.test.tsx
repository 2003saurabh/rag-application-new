import React from 'react';
import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { AdminRoute } from './AdminRoute';

vi.mock('./AuthContext', () => ({
  useAuth: vi.fn(),
}));

import { useAuth } from './AuthContext';
const mockUseAuth = vi.mocked(useAuth);

function renderWithRouter(initialPath: string) {
  return render(
    <MemoryRouter initialEntries={[initialPath]}>
      <Routes>
        <Route path="/login" element={<div>Login Page</div>} />
        <Route path="/chat" element={<div>Chat Page</div>} />
        <Route
          path="/admin"
          element={
            <AdminRoute>
              <div>Admin Page</div>
            </AdminRoute>
          }
        />
      </Routes>
    </MemoryRouter>
  );
}

describe('AdminRoute', () => {
  it('renders children when authenticated and admin', () => {
    mockUseAuth.mockReturnValue({
      isAuthenticated: true,
      isAdmin: true,
      isLoading: false,
    } as ReturnType<typeof useAuth>);

    renderWithRouter('/admin');
    expect(screen.getByText('Admin Page')).toBeInTheDocument();
  });

  it('redirects to /login when not authenticated', () => {
    mockUseAuth.mockReturnValue({
      isAuthenticated: false,
      isAdmin: false,
      isLoading: false,
    } as ReturnType<typeof useAuth>);

    renderWithRouter('/admin');
    expect(screen.getByText('Login Page')).toBeInTheDocument();
  });

  it('redirects to /chat when authenticated but not admin', () => {
    mockUseAuth.mockReturnValue({
      isAuthenticated: true,
      isAdmin: false,
      isLoading: false,
    } as ReturnType<typeof useAuth>);

    renderWithRouter('/admin');
    expect(screen.getByText('Chat Page')).toBeInTheDocument();
  });

  it('shows loading state while auth is loading', () => {
    mockUseAuth.mockReturnValue({
      isAuthenticated: false,
      isAdmin: false,
      isLoading: true,
    } as ReturnType<typeof useAuth>);

    renderWithRouter('/admin');
    expect(screen.getByText('Loading...')).toBeInTheDocument();
  });
});
