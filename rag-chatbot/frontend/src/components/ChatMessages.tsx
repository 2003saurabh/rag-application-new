import React, { useEffect, useRef } from 'react';
import type { ChatMessage } from '../types';
import { MessageBubble } from './MessageBubble';

interface ChatMessagesProps {
  messages: ChatMessage[];
  streamingContent: string;
  isStreaming: boolean;
}

const containerStyle: React.CSSProperties = {
  flex: 1,
  overflowY: 'auto',
  padding: '16px 24px',
};

const emptyStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  height: '100%',
  color: '#a0aec0',
  fontSize: 15,
};

export const ChatMessages: React.FC<ChatMessagesProps> = ({
  messages,
  streamingContent,
  isStreaming,
}) => {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, streamingContent]);

  if (messages.length === 0 && !isStreaming) {
    return (
      <div style={containerStyle}>
        <div style={emptyStyle}>Send a message to start the conversation.</div>
      </div>
    );
  }

  return (
    <div style={containerStyle} role="list" aria-label="Chat messages">
      {messages.map((msg, idx) => (
        <MessageBubble
          key={`${msg.timestamp}-${idx}`}
          role={msg.role}
          content={msg.content}
          sourceReferences={msg.source_references}
        />
      ))}
      {isStreaming && streamingContent && (
        <MessageBubble
          role="assistant"
          content={streamingContent}
          isStreaming
        />
      )}
      <div ref={bottomRef} />
    </div>
  );
};
