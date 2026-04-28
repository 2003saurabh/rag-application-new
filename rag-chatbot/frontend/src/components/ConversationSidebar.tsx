import React from 'react';
import type { ConversationSummary } from '../types';

interface ConversationSidebarProps {
  conversations: ConversationSummary[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onCreate: () => void;
  onDelete: (id: string) => void;
  loading?: boolean;
}

const sidebarStyle: React.CSSProperties = {
  width: 260,
  minWidth: 260,
  borderRight: '1px solid #e2e8f0',
  display: 'flex',
  flexDirection: 'column',
  backgroundColor: '#f7fafc',
  height: '100%',
};

const headerStyle: React.CSSProperties = {
  padding: '16px 12px 12px',
  borderBottom: '1px solid #e2e8f0',
};

const newChatBtnStyle: React.CSSProperties = {
  width: '100%',
  padding: '8px 12px',
  fontSize: 14,
  fontWeight: 600,
  color: '#fff',
  backgroundColor: '#3182ce',
  border: 'none',
  borderRadius: 6,
  cursor: 'pointer',
};

const listStyle: React.CSSProperties = {
  flex: 1,
  overflowY: 'auto',
  padding: '8px 0',
};

const itemBase: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'space-between',
  padding: '10px 12px',
  cursor: 'pointer',
  borderBottom: '1px solid #edf2f7',
  fontSize: 13,
  transition: 'background-color 0.15s',
};

const activeItemStyle: React.CSSProperties = {
  ...itemBase,
  backgroundColor: '#ebf4ff',
  fontWeight: 600,
};

const titleStyle: React.CSSProperties = {
  flex: 1,
  overflow: 'hidden',
  textOverflow: 'ellipsis',
  whiteSpace: 'nowrap',
  marginRight: 8,
};

const deleteBtnStyle: React.CSSProperties = {
  background: 'none',
  border: 'none',
  color: '#a0aec0',
  cursor: 'pointer',
  fontSize: 14,
  padding: '2px 4px',
  borderRadius: 4,
  lineHeight: 1,
};

const emptyStyle: React.CSSProperties = {
  padding: '24px 12px',
  color: '#a0aec0',
  fontSize: 13,
  textAlign: 'center',
};

export const ConversationSidebar: React.FC<ConversationSidebarProps> = ({
  conversations,
  activeId,
  onSelect,
  onCreate,
  onDelete,
  loading,
}) => {
  return (
    <aside style={sidebarStyle} aria-label="Conversations">
      <div style={headerStyle}>
        <button
          onClick={onCreate}
          style={newChatBtnStyle}
          disabled={loading}
          aria-label="New conversation"
        >
          + New Chat
        </button>
      </div>
      <div style={listStyle} role="list" aria-label="Conversation list">
        {conversations.length === 0 && !loading && (
          <div style={emptyStyle}>No conversations yet</div>
        )}
        {loading && conversations.length === 0 && (
          <div style={emptyStyle}>Loading...</div>
        )}
        {conversations.map((conv) => (
          <div
            key={conv.conversation_id}
            role="listitem"
            style={conv.conversation_id === activeId ? activeItemStyle : itemBase}
            onClick={() => onSelect(conv.conversation_id)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') onSelect(conv.conversation_id);
            }}
            tabIndex={0}
            aria-current={conv.conversation_id === activeId ? 'true' : undefined}
          >
            <span style={titleStyle} title={conv.title}>
              {conv.title || 'New Conversation'}
            </span>
            <button
              style={deleteBtnStyle}
              onClick={(e) => {
                e.stopPropagation();
                onDelete(conv.conversation_id);
              }}
              aria-label={`Delete conversation: ${conv.title}`}
              title="Delete"
            >
              ✕
            </button>
          </div>
        ))}
      </div>
    </aside>
  );
};
