export interface AuthTokens {
  accessToken: string;
  idToken: string;
  refreshToken: string;
}

export interface AuthUser {
  userId: string;
  email: string;
  groups: string[];
}

export interface DecodedJWT {
  sub: string;
  email?: string;
  'cognito:groups'?: string[];
  exp: number;
  iss: string;
  aud?: string;
  token_use?: string;
}

export interface SourceReference {
  filename: string;
  page_number: number;
}

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  source_references: SourceReference[];
  timestamp: string;
}

export interface ConversationSummary {
  conversation_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentInfo {
  document_id: string;
  filename: string;
  chunk_count: number;
  uploaded_at: string;
  status: string;
}
