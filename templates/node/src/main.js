#!/usr/bin/env node
// {{ID}} — {{TITLE}}
//
// Contract: lego 1.0. See spec/CONTRACT.md and spec/CONVENTIONS.md section 7.
//
// THE BOUNDARY. Reads one JSON request from stdin, dispatches one op, writes one
// JSON response to stdout. It contains no domain logic: when you add a behaviour it
// goes in service.js, not here.

const { SystemClock } = require('./adapters');
const { LegoError, UsageError } = require('./errors');
const { Logger } = require('./log');
const { TaskService } = require('./service');
const { validateInput, validateOutput } = require('./wire');

const MODULE_ID = '{{ID}}';
const CONTRACT = '1.0';

function emit(envelope, exitCode) {
  // stdout is the response channel: the only thing allowed to write here.
  // Never process.exit(): it truncates piped stdout.
  process.stdout.write(`${JSON.stringify(envelope)}\n`);
  process.exitCode = exitCode;
}

function errorEnvelope(callId, err) {
  return { contract: CONTRACT, callId, status: 'error', error: err.toDict() };
}

async function readStdin() {
  // stdin is a stream: read to EOF, never a single 'data' event.
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString('utf8');
}

async function main() {
  const raw = await readStdin();

  let req;
  try {
    req = raw.trim() ? JSON.parse(raw) : {};
  } catch (e) {
    return emit(errorEnvelope('', new UsageError('BAD_ENVELOPE', `stdin is not JSON: ${e.message}`)), 2);
  }

  if (!req || typeof req !== 'object' || Array.isArray(req)) {
    return emit(errorEnvelope('', new UsageError('BAD_ENVELOPE',
      'the request must be a JSON object')), 2);
  }

  const callId = req.callId || '';

  // Logging is available as soon as the envelope is readable, so even a caller
  // mistake is diagnosable from stderr.
  const env = (req.context && typeof req.context.env === 'object' && req.context.env) || {};
  const log = new Logger(MODULE_ID, callId, env.LEGO_LOG_LEVEL);

  if (req.moduleId !== MODULE_ID) {
    const err = new UsageError('MODULE_ID_MISMATCH',
      `this is ${MODULE_ID}, was addressed as ${JSON.stringify(req.moduleId)}`);
    log.warn('addressed as the wrong module', { addressedAs: req.moduleId });
    return emit(errorEnvelope(callId, err), 2);
  }

  const op = req.op || 'run';
  if (op !== 'run') {
    const err = new UsageError('UNKNOWN_OP', `no such op: ${JSON.stringify(op)}`);
    log.warn('unknown op requested', { op });
    return emit(errorEnvelope(callId, err), 2);
  }

  const payload = req.input || {};
  if (typeof payload !== 'object' || Array.isArray(payload)) {
    const err = new UsageError('BAD_INPUT', 'input must be an object');
    log.warn('input was not an object');
    return emit(errorEnvelope(callId, err), 2);
  }

  // Type safety at the boundary: the same JSON Schema the app validates against,
  // checked here so a wrong shape fails with a report instead of an undefined.
  const problems = validateInput(op, payload);
  if (problems.length > 0) {
    const err = new UsageError('BAD_INPUT',
      `input does not satisfy schemas/${op}.input.json`, { problems: problems.slice(0, 10) });
    log.warn('input failed schema validation', { problems: problems.slice(0, 5) });
    return emit(errorEnvelope(callId, err), 2);
  }

  // Construct the adapters at the edge and inject them.
  const service = new TaskService({ clock: new SystemClock(), log });

  try {
    const output = await service.run(payload);

    // Self-check before replying: an off-schema output is a bug in this module.
    const outputProblems = validateOutput(op, output);
    if (outputProblems.length > 0) {
      log.error('output does not satisfy its own schema',
                { problems: outputProblems.slice(0, 5) });
      return emit(errorEnvelope(callId, new LegoError('INTERNAL',
        `output does not satisfy schemas/${op}.output.json`,
        { details: { problems: outputProblems.slice(0, 10) } })), 1);
    }

    return emit({ contract: CONTRACT, callId, status: 'ok', output }, 0);
  } catch (err) {
    if (err instanceof UsageError) {
      log.warn('usage error', { code: err.code, message: err.message });
      return emit(errorEnvelope(callId, err), 2);
    }
    if (err instanceof LegoError) {
      log.error('run failed', { code: err.code, message: err.message, retryable: err.retryable });
      return emit(errorEnvelope(callId, err), 1);
    }
    // We caught it, so we can describe it: a handled failure, not a crash.
    log.error('unhandled exception', {
      errorType: err && err.constructor ? err.constructor.name : typeof err,
      message: String(err && err.message ? err.message : err),
    });
    return emit(errorEnvelope(callId, new LegoError('INTERNAL', String(err), { retryable: false })), 1);
  }
}

// An unhandled rejection exits 1 -- the same code as a handled error. Always
// terminate explicitly so the app can tell a reported failure from a crash.
main().catch((err) => {
  process.stderr.write(`${err && err.stack ? err.stack : String(err)}\n`);
  emit({
    contract: CONTRACT,
    callId: '',
    status: 'error',
    error: { code: 'INTERNAL', message: String(err && err.message ? err.message : err), retryable: false },
  }, 1);
});
