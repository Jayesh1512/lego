// Structured logging. stderr only, JSON Lines.
// Spec: spec/CONVENTIONS.md section 8. Nothing here may write to stdout: stdout is
// the response channel, and one stray line destroys the envelope.

const LEVELS = { debug: 10, info: 20, warn: 30, error: 40 };

// Key names redacted automatically. Do not rely on this alone -- never pass a
// secret to a logger in the first place.
const REDACT_KEYS = ['password', 'token', 'secret', 'authorization', 'cookie', 'apikey'];
const MAX_RECORDS = 1000;
const MAX_STRING = 4000;

function redact(value) {
  if (Array.isArray(value)) return value.map(redact);
  if (value && typeof value === 'object') {
    const out = {};
    for (const [key, item] of Object.entries(value)) {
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

class Logger {
  constructor(moduleId, callId = '', level = null, stream = null) {
    this.moduleId = moduleId;
    this.callId = callId;
    this.stream = stream || process.stderr;
    this.threshold = LEVELS[String(level || process.env.LEGO_LOG_LEVEL || 'info').toLowerCase()]
      ?? LEVELS.info;
    this.written = 0;
    this.fixed = {};
  }

  debug(msg, fields = {}) { this.emit('debug', msg, fields); }
  info(msg, fields = {}) { this.emit('info', msg, fields); }
  warn(msg, fields = {}) { this.emit('warn', msg, fields); }
  error(msg, fields = {}) { this.emit('error', msg, fields); }

  child(fields = {}) {
    const clone = new Logger(this.moduleId, this.callId, 'debug', this.stream);
    clone.threshold = this.threshold;
    clone.written = this.written;
    clone.fixed = { ...this.fixed, ...fields };
    return clone;
  }

  emit(level, msg, fields) {
    if (LEVELS[level] < this.threshold || this.written >= MAX_RECORDS) return;
    const record = {
      ts: new Date().toISOString(),
      level,
      msg,
      module: this.moduleId,
      ...(this.callId ? { callId: this.callId } : {}),
      ...this.fixed,
      ...redact(fields),
    };
    try {
      this.stream.write(`${JSON.stringify(record)}\n`);
      this.written += 1;
    } catch {
      // Logging must never change behaviour.
    }
  }
}

class NullLogger extends Logger {
  constructor() {
    super('', '');
    this.threshold = 999;
  }

  emit() { /* discards */ }
}

module.exports = { Logger, NullLogger, redact, LEVELS };
