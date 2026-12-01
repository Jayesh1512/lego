#!/usr/bin/env node
// Reference module in a DIFFERENT language from the echo module.
// Proof that the contract is not a Python convention.

let raw = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (chunk) => { raw += chunk; });
process.stdin.on('end', () => {
  let req;
  try {
    req = raw.trim() ? JSON.parse(raw) : {};
  } catch (e) {
    reply({
      contract: '1.0',
      callId: '',
      status: 'error',
      error: { code: 'BAD_ENVELOPE', message: `stdin is not JSON: ${e.message}`, retryable: false },
    }, 2);
    return;
  }

  const callId = req.callId || '';

  if (req.moduleId !== 'lego.uppercase') {
    reply({
      contract: '1.0',
      callId,
      status: 'error',
      error: {
        code: 'MODULE_ID_MISMATCH',
        message: `this is lego.uppercase, was addressed as ${JSON.stringify(req.moduleId)}`,
        retryable: false,
      },
    }, 2);
    return;
  }

  const input = req.input || {};
  if (typeof input.text !== 'string') {
    reply({
      contract: '1.0',
      callId,
      status: 'error',
      error: {
        code: 'BAD_INPUT',
        message: 'input.text must be a string',
        retryable: false,
        details: { received: typeof input.text },
      },
    }, 1);
    return;
  }

  // honour the caller's deadline if it is absurdly small
  const deadline = req.context && req.context.deadlineMs;
  if (typeof deadline === 'number' && deadline < 1) {
    reply({
      contract: '1.0',
      callId,
      status: 'error',
      error: { code: 'DEADLINE_TOO_SMALL', message: 'deadlineMs leaves no room to work', retryable: true },
    }, 1);
    return;
  }

  reply({
    contract: '1.0',
    callId,
    status: 'ok',
    output: { text: input.text.toUpperCase(), length: input.text.length },
    metrics: { durationMs: 0, runtime: 'node' },
  }, 0);
});

function reply(envelope, code) {
  process.stdout.write(JSON.stringify(envelope) + '\n');
  process.exitCode = code;
}
