// Typed errors. The boundary turns these into error envelopes.
// Spec: spec/CONVENTIONS.md section 7. Codes are SCREAMING_SNAKE_CASE and stable --
// an app matches on the code, never on the message.

class LegoError extends Error {
  constructor(code, message, { retryable = false, details = null } = {}) {
    super(message);
    this.name = 'LegoError';
    this.code = code;
    this.retryable = retryable;
    this.details = details;
  }

  toDict() {
    const payload = {
      code: this.code,
      message: this.message,
      retryable: this.retryable,
    };
    if (this.details) payload.details = this.details;
    return payload;
  }
}

// The caller broke the contract. Exits 2, not 1.
class UsageError extends LegoError {
  constructor(code, message, details = null) {
    super(code, message, { retryable: false, details });
    this.name = 'UsageError';
  }
}

module.exports = { LegoError, UsageError };
