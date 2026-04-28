import React, { useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider, useAuth } from './auth/AuthContext';
import { ProtectedRoute } from './auth/ProtectedRoute';
import { AdminRoute } from './auth/AdminRoute';
import { configureApiClient } from './api/client';
import { LoginPage } from './pages/LoginPage';
import { ChatPage } from './pages/ChatPage';
import { AdminPage } from './pages/AdminPage';

const ApiClientConfigurator: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { getAccessToken, logout } = useAuth();

  useEffect(() => {
    configureApiClient({
      getAccessToken,
      onUnauthorized: logout,
    });
  }, [getAccessToken, logout]);

  return <>{children}</>;
};

const App: React.FC = () => {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ApiClientConfigurator>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/chat"
              element={
                <ProtectedRoute>
                  <ChatPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin"
              element={
                <AdminRoute>
                  <AdminPage />
                </AdminRoute>
              }
            />
            <Route path="*" element={<Navigate to="/chat" replace />} />
          </Routes>
        </ApiClientConfigurator>
      </AuthProvider>
    </BrowserRouter>
  );
};

export default App;
