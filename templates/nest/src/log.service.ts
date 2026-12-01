/**
 * NestJS logger that writes JSON Lines to stderr.
 *
 * Spec: spec/CONVENTIONS.md sections 7 and 8.6.
 *
 * This exists because Nest's default Logger writes to STDOUT, which is the response
 * channel -- letting it run would corrupt the envelope. Wiring this in is better than
 * passing `logger: false`, which silently discards diagnostics.
 */
import { Injectable, LoggerService } from '@nestjs/common';
import { MODULE_ID } from './module-id';

const LEVELS: Record<string, number> = { debug: 10, info: 20, warn: 30, error: 40 };

// Nest's bootstrap logs its own lifecycle at info, once per call. They are real
// diagnostics but they are framework noise, not the module's story, so they are
// demoted to debug.
const FRAMEWORK_CONTEXTS = [
  'NestFactory', 'InstanceLoader', 'NestApplication', 'RoutesResolver', 'RouterExplorer',
];

// One process handles exactly one call, so the current callId can live here and be
// read by the instance the container injected as well as the one main.ts created.
let currentCallId = '';

export function setLogCallId(callId: string): void {
  currentCallId = callId;
}
const REDACT_KEYS = ['password', 'token', 'secret', 'authorization', 'cookie', 'apikey'];
const MAX_RECORDS = 1000;
const MAX_STRING = 4000;

function redact(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(redact);
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {};
    for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
      out[key] = REDACT_KEYS.some((r) => key.toLowerCase().includes(r))
        ? '[redacted]'
        : redact(item);
    }
    return out;
  }
  if (typeof value === 'string' && value.length > MAX_STRING) {
    return `${value.slice(0, MAX_STRING)}...[${value.length} chars]`;
  }
  return value;
}

@Injectable()
export class JsonLoggerService implements LoggerService {
  private threshold = LEVELS[
    String(process.env.LEGO_LOG_LEVEL ?? 'info').toLowerCase()
  ] ?? LEVELS.info;
  private written = 0;

  // No constructor parameters: Nest cannot resolve a plain `string` dependency,
  // and a one-process-per-call module needs none. Correlation comes from the
  // module-level callId above.
  log(message: unknown, context?: string): void { this.emit('info', message, context); }
  warn(message: unknown, context?: string): void { this.emit('warn', message, context); }
  error(message: unknown, context?: string): void { this.emit('error', message, context); }
  debug(message: unknown, context?: string): void { this.emit('debug', message, context); }
  verbose(message: unknown, context?: string): void { this.emit('debug', message, context); }

  private emit(level: string, message: unknown, context?: string): void {
    if (context && FRAMEWORK_CONTEXTS.includes(context) && level !== 'error') {
      level = 'debug';
    }
    if ((LEVELS[level] ?? 20) < this.threshold || this.written >= MAX_RECORDS) return;

    // spec/CONVENTIONS.md 8.2: `msg` is a short human sentence, never a JSON blob.
    let text: string;
    let extra: Record<string, unknown> | undefined;
    if (typeof message === 'string') {
      text = message;
    } else if (message && typeof message === 'object' && typeof (message as any).msg === 'string') {
      const { msg, ...rest } = message as { msg: string } & Record<string, unknown>;
      text = msg;
      extra = rest;
    } else {
      try { text = JSON.stringify(message); } catch { text = String(message); }
    }

    const record: Record<string, unknown> = {
      ts: new Date().toISOString(),
      level,
      msg: text,
      module: MODULE_ID,
    };
    if (currentCallId) record.callId = currentCallId;
    if (context) record.context = context;
    if (extra && Object.keys(extra).length > 0) {
      record.fields = redact(extra);
    }

    try {
      process.stderr.write(`${JSON.stringify(record)}\n`);
      this.written += 1;
    } catch {
      // Logging must never change behaviour.
    }
  }
}
