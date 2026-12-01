#!/usr/bin/env node
// {{ID}} — {{TITLE}}
// Contract: lego 1.0.  See spec/CONTRACT.md.
// Read one JSON request on stdin, write one JSON response on stdout.
// Logs go to console.error, never console.log.

const MODULE_ID = '{{ID}}';
const CONTRACT = '1.0';

function fail(callId, code, message, retryable, exitCode = 1) {
  process.stdout.write(JSON.stringify({
    contract: CONTRACT,
    callId,
    status: 'error',
    error: { code, message, retryable },
  }) + '\n');
  process.exitCode = exitCode;
}

let raw = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (c) => { raw += c; });
process.stdin.on('end', () => {
  let req;
  try {
    req = raw.trim() ? JSON.parse(raw) : {};
  } catch (e) {
    return fail('', 'BAD_ENVELOPE', `stdin is not JSON: ${e.message}`, false, 2);
  }

  const callId = req.callId || '';

  if (req.moduleId !== MODULE_ID) {
    return fail(callId, 'MODULE_ID_MISMATCH',
      `this is ${MODULE_ID}, was addressed as ${JSON.stringify(req.moduleId)}`, false, 2);
  }

  const op = req.op || 'run';
  if (op !== 'run') {
    return fail(callId, 'UNKNOWN_OP', `no such op: ${JSON.stringify(op)}`, false, 2);
  }

  const input = req.input || {};
  if (typeof input !== 'object' || Array.isArray(input)) {
    return fail(callId, 'BAD_INPUT', 'input must be an object', false, 2);
  }

  // ---- do the work here ---------------------------------------------------
  const output = { ok: true };
  // -------------------------------------------------------------------------

  process.stdout.write(JSON.stringify({
    contract: CONTRACT,
    callId,
    status: 'ok',
    output,
  }) + '\n');
  process.exitCode = 0;
});
