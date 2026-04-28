import React, { useState, useRef, useEffect } from 'react';

interface ChatInputProps {
  onSend: (message: string) => void;
  disabled?: boolean;
}

const formStyle: React.CSSProperties = {
  display: 'flex',
  gap: 8,
  padding: '12px 24px',
  borderTop: '1px solid #e2e8f0',
  backgroundColor: '#fff',
};

const inputStyle: React.CSSProperties = {
  flex: 1,
  padding: '10px 14px',
  fontSize: 14,
  border: '1px solid #cbd5e0',
  borderRadius: 8,
  outline: 'none',
  resize: 'none',
  fontFamily: 'inherit',
  lineHeight: 1.4,
  minHeight: 42,
  maxHeight: 120,
};

const buttonStyle: React.CSSProperties = {
  padding: '10px 20px',
  fontSize: 14,
  fontWeight: 600,
  color: '#fff',
  backgroundColor: '#3182ce',
  border: 'none',
  borderRadius: 8,
  cursor: 'pointer',
  alignSelf: 'flex-end',
};

const disabledButtonStyle: React.CSSProperties = {
  ...buttonStyle,
  backgroundColor: '#a0aec0',
  cursor: 'not-allowed',
};

export const ChatInput: React.FC<ChatInputProps> = ({ onSend, disabled }) => {
  const [text, setText] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    if (!disabled) {
      textareaRef.current?.focus();
    }
  }, [disabled]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setText('');
    // Reset textarea height
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit(e);
    }
  };

  const handleInput = () => {
    const el = textareaRef.current;
    if (el) {
      el.style.height = 'auto';
      el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
    }
  };

  const canSend = text.trim().length > 0 && !disabled;

  return (
    <form onSubmit={handleSubmit} style={formStyle}>
      <textarea
        ref={textareaRef}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={handleKeyDown}
        onInput={handleInput}
        placeholder="Type a message..."
        aria-label="Message input"
        rows={1}
        style={inputStyle}
        disabled={disabled}
      />
      <button
        type="submit"
        disabled={!canSend}
        style={canSend ? buttonStyle : disabledButtonStyle}
        aria-label="Send message"
      >
        Send
      </button>
    </form>
  );
};
