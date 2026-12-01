#!/usr/bin/env node
'use strict';
const MODULE_ID = 'acme.textstats';
const CONTRACT = '1.0';

// One place that emits. Flush is guaranteed because we set exitCode, never
// call process.exit() -- process.exit() truncates piped stdout.
function emit(envelope, exitCode) {
  process.stdout.write(JSON.stringify(envelope) + '\n');
  process.exitCode = exitCode;
}

function fail(callId, code, message, retryable, exitCode = 1) {
  emit({ contract: CONTRACT, callId, status: 'error',
         error: { code, message, retryable } }, exitCode);
}

async function readStdin() {
  // stdin is a stream: it can arrive in many chunks. Never assume one 'data'.
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString('utf8');
}

async function analyse(text) {
  // Stand-in for real async work (a fetch, a file read, an LLM call).
  await new Promise((r) => setImmediate(r));
  return {
    words: text.trim() ? text.trim().split(/\s+/).length : 0,
    lines: text.split('\n').length,
    chars: text.length,
  };
}

async function main() {
  const raw = await readStdin();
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
  if ((req.op || 'run') !== 'run') {
    return fail(callId, 'UNKNOWN_OP', `no such op: ${JSON.stringify(req.op)}`, false, 2);
  }
  const input = req.input || {};
  if (typeof input.text !== 'string') {
    return fail(callId, 'BAD_INPUT', 'input.text must be a string', false, 1);
  }

  const stats = await analyse(input.text);
  emit({ contract: CONTRACT, callId, status: 'ok', output: stats }, 0);
}

// Without this, a rejected promise becomes an unhandled rejection, which Node
// exits with code 1 -- indistinguishable from a handled error. Catch everything.
main().catch((err) => {
  process.stderr.write(`fatal: ${err && err.stack ? err.stack : err}\n`);
  emit({ contract: CONTRACT, callId: '', status: 'error',
         error: { code: 'INTERNAL', message: String(err && err.message || err),
                  retryable: false } }, 1);
});
