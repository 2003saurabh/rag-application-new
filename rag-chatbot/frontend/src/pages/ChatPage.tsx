import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useAuth } from '../auth/AuthContext';
import { apiClient, API_BASE_URL } from '../api/client';
import { ConversationSidebar } from '../components/ConversationSidebar';
import { ChatMessages } from '../components/ChatMessages';
import { ChatInput } from '../components/ChatInput';
import type { ConversationSummary, ChatMessage, SourceReference } from '../types';

/* ------------------------------------------------------------------ */
/*  SSE stream consumer using fetch + ReadableStream                  */
/* ------------------------------------------------------------------ */

interface StreamCallbacks {
  onToken: (token: string) => void;
  onSources: (sources: SourceReference[]) => void;
  onDone: () => void;
  onError: (err: Error) => void;
}

function consumeSSEStream(
  url: string,
  body: { message: string },
  token: string | null,
  callbacks: StreamCallbacks,
): AbortController {
  const controller = new AbortController();

  (async () => {
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      if (token) headers['Authorization'] = `Bearer ${token}`;

      const response = await fetch(url, {
        method: 'POST',
        headers,
        body: JSON.stringify(body),
        signal: controller.signal,
      });

      if (!response.ok) {
        throw new Error(`Chat request failed: ${response.status}`);
      }

      const reader = response.body?.getReader();
      if (!reader) throw new Error('No response body');

      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        // Keep the last potentially incomplete line in the buffer
        buffer = lines.pop() ?? '';

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const payload = line.slice(6); // strip "data: "

          if (payload === '[DONE]') {
            callbacks.onDone();
            return;
          }

          // Try parsing as JSON (sources event)
          if (payload.startsWith('{')) {
            try {
              const parsed = JSON.parse(payload);
              if (parsed.sources) {
                callbacks.onSources(parsed.sources);
                continue;
              }
            } catch {
              // Not JSON — treat as token
            }
          }

          callbacks.onToken(payload);
        }
      }

      // If we exit the loop without [DONE], still signal done
      callbacks.onDone();
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        callbacks.onError(err as Error);
      }
    }
  })();

  return controller;
}

/* ------------------------------------------------------------------ */
/*  Styles                                                            */
/* ------------------------------------------------------------------ */

const pageStyle: React.CSSProperties = {
  display: 'flex',
  height: '100vh',
  fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
};

const mainStyle: React.CSSProperties = {
  flex: 1,
  display: 'flex',
  flexDirection: 'column',
  minWidth: 0,
};

const topBarStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  padding: '10px 24px',
  borderBottom: '1px solid #e2e8f0',
  backgroundColor: '#fff',
  minHeight: 48,
};

const titleStyle: React.CSSProperties = {
  fontSize: 16,
  fontWeight: 600,
  color: '#2d3748',
  overflow: 'hidden',
  textOverflow: 'ellipsis',
  whiteSpace: 'nowrap',
};

const logoutBtnStyle: React.CSSProperties = {
  padding: '6px 14px',
  fontSize: 13,
  color: '#4a5568',
  backgroundColor: '#edf2f7',
  border: '1px solid #e2e8f0',
  borderRadius: 6,
  cursor: 'pointer',
};

const errorStyle: React.CSSProperties = {
  padding: '8px 24px',
  backgroundColor: '#fed7d7',
  color: '#c53030',
  fontSize: 13,
};

/* ------------------------------------------------------------------ */
/*  ChatPage Component                                                */
/* ------------------------------------------------------------------ */

export const ChatPage: React.FC = () => {
  const { logout, getAccessToken, user } = useAuth();

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [streamingContent, setStreamingContent] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [loadingConvs, setLoadingConvs] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  /* ---------- Load conversations on mount ---------- */
  const fetchConversations = useCallback(async () => {
    try {
      setLoadingConvs(true);
      const data = await apiClient.get<ConversationSummary[]>('/api/conversations');
      setConversations(data);
    } catch (err) {
      setError('Failed to load conversations');
      console.error(err);
    } finally {
      setLoadingConvs(false);
    }
  }, []);

  useEffect(() => {
    fetchConversations();
  }, [fetchConversations]);

  /* ---------- Load messages when active conversation changes ---------- */
  const fetchMessages = useCallback(async (convId: string) => {
    try {
      setError(null);
      const data = await apiClient.get<{ conversation_id: string; messages: ChatMessage[] }>(
        `/api/conversations/${convId}`,
      );
      setMessages(data.messages);
    } catch (err) {
      setError('Failed to load conversation history');
      console.error(err);
    }
  }, []);

  useEffect(() => {
    if (activeConvId) {
      fetchMessages(activeConvId);
    } else {
      setMessages([]);
    }
  }, [activeConvId, fetchMessages]);

  /* ---------- Create new conversation ---------- */
  const handleCreateConversation = useCallback(async () => {
    try {
      setError(null);
      const conv = await apiClient.post<ConversationSummary>('/api/conversations');
      setConversations((prev) => [conv, ...prev]);
      setActiveConvId(conv.conversation_id);
      setMessages([]);
    } catch (err) {
      setError('Failed to create conversation');
      console.error(err);
    }
  }, []);

  /* ---------- Delete conversation ---------- */
  const handleDeleteConversation = useCallback(
    async (convId: string) => {
      try {
        setError(null);
        await apiClient.delete(`/api/conversations/${convId}`);
        setConversations((prev) => prev.filter((c) => c.conversation_id !== convId));
        if (activeConvId === convId) {
          setActiveConvId(null);
          setMessages([]);
        }
      } catch (err) {
        setError('Failed to delete conversation');
        console.error(err);
      }
    },
    [activeConvId],
  );

  /* ---------- Select conversation ---------- */
  const handleSelectConversation = useCallback((convId: string) => {
    setError(null);
    setActiveConvId(convId);
  }, []);

  /* ---------- Send message with SSE streaming ---------- */
  const handleSendMessage = useCallback(
    async (text: string) => {
      if (!activeConvId || isStreaming) return;

      setError(null);

      // Optimistically add user message
      const userMsg: ChatMessage = {
        role: 'user',
        content: text,
        source_references: [],
        timestamp: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, userMsg]);
      setIsStreaming(true);
      setStreamingContent('');

      let fullContent = '';
      let sources: SourceReference[] = [];

      const url = `${API_BASE_URL}/api/chat/${activeConvId}`;
      const token = getAccessToken();

      abortRef.current = consumeSSEStream(url, { message: text }, token, {
        onToken: (tok) => {
          fullContent += tok;
          setStreamingContent(fullContent);
        },
        onSources: (srcs) => {
          sources = srcs;
        },
        onDone: () => {
          // Add the completed assistant message
          const assistantMsg: ChatMessage = {
            role: 'assistant',
            content: fullContent,
            source_references: sources,
            timestamp: new Date().toISOString(),
          };
          setMessages((prev) => [...prev, assistantMsg]);
          setStreamingContent('');
          setIsStreaming(false);
          abortRef.current = null;

          // Refresh conversation list to pick up title updates
          fetchConversations();
        },
        onError: (err) => {
          setError(err.message || 'Failed to get response');
          setIsStreaming(false);
          setStreamingContent('');
          abortRef.current = null;
        },
      });
    },
    [activeConvId, isStreaming, getAccessToken, fetchConversations],
  );

  /* ---------- Cleanup on unmount ---------- */
  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  /* ---------- Active conversation title ---------- */
  const activeTitle =
    conversations.find((c) => c.conversation_id === activeConvId)?.title ?? 'Chat';

  return (
    <div style={pageStyle}>
      <ConversationSidebar
        conversations={conversations}
        activeId={activeConvId}
        onSelect={handleSelectConversation}
        onCreate={handleCreateConversation}
        onDelete={handleDeleteConversation}
        loading={loadingConvs}
      />
      <div style={mainStyle}>
        <div style={topBarStyle}>
          <span style={titleStyle}>{activeConvId ? activeTitle : 'RAG Chatbot'}</span>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            {user && (
              <span style={{ fontSize: 13, color: '#718096' }}>{user.email}</span>
            )}
            <button onClick={logout} style={logoutBtnStyle}>
              Logout
            </button>
          </div>
        </div>
        {error && <div style={errorStyle} role="alert">{error}</div>}
        <ChatMessages
          messages={messages}
          streamingContent={streamingContent}
          isStreaming={isStreaming}
        />
        {activeConvId ? (
          <ChatInput onSend={handleSendMessage} disabled={isStreaming} />
        ) : (
          <div
            style={{
              padding: '16px 24px',
              borderTop: '1px solid #e2e8f0',
              color: '#a0aec0',
              fontSize: 14,
              textAlign: 'center',
            }}
          >
            Select or create a conversation to start chatting
          </div>
        )}
      </div>
    </div>
  );
};
