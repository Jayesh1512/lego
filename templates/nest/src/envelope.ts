/** The wire format from spec/CONTRACT.md. Never invent fields here. */
import type { ErrorPayload } from './errors';

export interface RequestEnvelope {
  contract: string;
  callId: string;
  moduleId: string;
  op?: string;
  input?: Record<string, unknown>;
  context?: {
    cwd?: string;
    deadlineMs?: number;
    env?: Record<string, string>;
  };
}

export interface ResponseEnvelope {
  contract: string;
  callId: string;
  status: 'ok' | 'error';
  output?: Record<string, unknown>;
  error?: ErrorPayload;
  metrics?: Record<string, unknown>;
}
