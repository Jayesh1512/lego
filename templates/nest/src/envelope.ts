/** The wire format from spec/CONTRACT.md. Never invent fields here. */

export interface RequestEnvelope {
  contract: string;
  callId: string;
  moduleId: string;
  op?: string;
  input?: Record<string, unknown>;
  context?: { cwd?: string; deadlineMs?: number };
}

export interface ResponseEnvelope {
  contract: string;
  callId: string;
  status: 'ok' | 'error';
  output?: Record<string, unknown>;
  error?: {
    code: string;
    message: string;
    retryable: boolean;
    details?: Record<string, unknown>;
  };
  metrics?: Record<string, unknown>;
}
