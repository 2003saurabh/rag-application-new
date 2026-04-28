import React from 'react';
import type { SourceReference } from '../types';

interface SourceCitationsProps {
  sources: SourceReference[];
}

const containerStyle: React.CSSProperties = {
  display: 'flex',
  flexWrap: 'wrap',
  gap: 6,
  marginTop: 6,
};

const badgeStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
  padding: '2px 8px',
  fontSize: 12,
  color: '#4a5568',
  backgroundColor: '#edf2f7',
  borderRadius: 4,
  border: '1px solid #e2e8f0',
};

const iconStyle: React.CSSProperties = {
  fontSize: 11,
};

export const SourceCitations: React.FC<SourceCitationsProps> = ({ sources }) => {
  if (!sources || sources.length === 0) return null;

  return (
    <div style={containerStyle} aria-label="Source citations">
      {sources.map((src, idx) => (
        <span key={`${src.filename}-${src.page_number}-${idx}`} style={badgeStyle}>
          <span style={iconStyle} aria-hidden="true">📄</span>
          {src.filename} — p.{src.page_number}
        </span>
      ))}
    </div>
  );
};
