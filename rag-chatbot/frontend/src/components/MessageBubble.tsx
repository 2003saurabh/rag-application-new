import React from 'react';
import type { SourceReference } from '../types';
import { SourceCitations } from './SourceCitations';

interface MessageBubbleProps {
  role: 'user' | 'assistant';
  content: string;
  sourceReferences?: SourceReference[];
  isStreaming?: boolean;
}

const rowBase: React.CSSProperties = {
  display: 'flex',
  marginBottom: 12,
};

const bubbleBase: React.CSSProperties = {
  maxWidth: '75%',
  padding: '10px 14px',
  borderRadius: 12,
  fontSize: 14,
  lineHeight: 1.5,
  wordBreak: 'break-word',
  whiteSpace: 'pre-wrap',
};

const userBubble: React.CSSProperties = {
  ...bubbleBase,
  backgroundColor: '#3182ce',
  color: '#fff',
  borderBottomRightRadius: 4,
};

const assistantBubble: React.CSSProperties = {
  ...bubbleBase,
  backgroundColor: '#f7fafc',
  color: '#1a202c',
  border: '1px solid #e2e8f0',
  borderBottomLeftRadius: 4,
};

export const MessageBubble: React.FC<MessageBubbleProps> = ({
  role,
  content,
  sourceReferences,
  isStreaming,
}) => {
  const isUser = role === 'user';

  return (
    <div
      style={{ ...rowBase, justifyContent: isUser ? 'flex-end' : 'flex-start' }}
      role="listitem"
    >
      <div style={isUser ? userBubble : assistantBubble}>
        <div>{content}{isStreaming && <span aria-label="typing indicator">▍</span>}</div>
        {!isUser && sourceReferences && (
          <SourceCitations sources={sourceReferences} />
        )}
      </div>
    </div>
  );
};
