import 'reflect-metadata';
import { NestFactory } from '@nestjs/core';
import { AppModule } from './app.module';
import { TaskService } from './service';
import { RequestEnvelope, ResponseEnvelope } from './envelope';
import { CONTRACT, MODULE_ID } from './module-id';
import { JsonLoggerService, setLogCallId } from './log.service';
import { LegoError, UsageError } from './errors';
import { validateInput, validateOutput } from './wire';

/**
 * THE BOUNDARY between the NestJS container and the lego contract.
 *
 * Spec: spec/CONVENTIONS.md sections 7 and 8.6.
 *
 * Reads one JSON request from stdin, dispatches one op, writes one JSON response to
 * stdout. It contains no domain logic: when you add a behaviour it goes in
 * service.ts, not here.
 *
 * Three things this file does that Nest would otherwise get wrong:
 *   - supplies a logger that writes JSON Lines to stderr (Nest's default writes to
 *     stdout and would corrupt the envelope);
 *   - sets process.exitCode instead of calling process.exit(), which truncates;
 *   - closes the container in a finally, or the process never exits.
 */

function emit(envelope: unknown, exitCode: number): void {
  process.stdout.write(`${JSON.stringify(envelope)}\n`);
  process.exitCode = exitCode;
}

function errorEnvelope(callId: string, err: LegoError): ResponseEnvelope {
  return { contract: CONTRACT, callId, status: 'error', error: err.toDict() };
}

async function readStdin(): Promise<string> {
  // stdin is a stream: read to EOF, never a single 'data' event.
  const chunks: Buffer[] = [];
  for await (const chunk of process.stdin) chunks.push(chunk as Buffer);
  return Buffer.concat(chunks).toString('utf8');
}

async function main(): Promise<void> {
  const raw = await readStdin();

  let req: RequestEnvelope;
  try {
    req = JSON.parse(raw) as RequestEnvelope;
  } catch (e) {
    emit(errorEnvelope('', new UsageError('BAD_ENVELOPE',
      `stdin is not JSON: ${(e as Error).message}`)), 2);
    return;
  }

  if (!req || typeof req !== 'object' || Array.isArray(req)) {
    emit(errorEnvelope('', new UsageError('BAD_ENVELOPE',
      'the request must be a JSON object')), 2);
    return;
  }

  const callId = req.callId ?? '';

  // Set the callId before anything logs, so framework and app lines correlate.
  setLogCallId(callId);

  const app = await NestFactory.createApplicationContext(AppModule, {
    logger: new JsonLoggerService(),
  });
  const log = new JsonLoggerService();

  try {
    const service = app.get(TaskService);

    if (req.moduleId !== MODULE_ID) {
      // A wrong moduleId is a wiring bug in the app, not ours to absorb.
      log.warn({ msg: 'addressed as the wrong module', addressedAs: req.moduleId }, 'main');
      emit(errorEnvelope(callId, new UsageError('MODULE_ID_MISMATCH',
        `this is ${MODULE_ID}, was addressed as ${String(req.moduleId)}`)), 2);
      return;
    }

    const op = req.op ?? 'run';
    if (op !== 'run') {
      log.warn({ msg: 'unknown op requested', op }, 'main');
      emit(errorEnvelope(callId, new UsageError('UNKNOWN_OP', `no such op: ${op}`)), 2);
      return;
    }

    const payload = req.input ?? {};
    if (typeof payload !== 'object' || Array.isArray(payload)) {
      log.warn({ msg: 'input was not an object' }, 'main');
      emit(errorEnvelope(callId, new UsageError('BAD_INPUT', 'input must be an object')), 2);
      return;
    }

    // Type safety at the boundary: the same JSON Schema the app validates against,
    // checked here so a wrong shape fails with a report instead of a TypeError.
    const problems = validateInput(op, payload);
    if (problems.length > 0) {
      log.warn({ msg: 'input failed schema validation', problems: problems.slice(0, 5) }, 'main');
      emit(errorEnvelope(callId, new UsageError('BAD_INPUT',
        `input does not satisfy schemas/${op}.input.json`,
        { problems: problems.slice(0, 10) })), 2);
      return;
    }

    const output = await service.run(payload);

    // Self-check before replying: an off-schema output is a bug in this module.
    const outputProblems = validateOutput(op, output);
    if (outputProblems.length > 0) {
      log.error({ msg: 'output does not satisfy its own schema',
                  problems: outputProblems.slice(0, 5) }, 'main');
      emit(errorEnvelope(callId, new LegoError('INTERNAL',
        `output does not satisfy schemas/${op}.output.json`,
        { details: { problems: outputProblems.slice(0, 10) } })), 1);
      return;
    }

    emit({ contract: CONTRACT, callId, status: 'ok', output }, 0);
  } catch (err) {
    if (err instanceof UsageError) {
      log.warn({ msg: 'usage error', code: err.code, message: err.message }, 'main');
      emit(errorEnvelope(callId, err), 2);
    } else if (err instanceof LegoError) {
      log.error({ msg: 'run failed', code: err.code, message: err.message,
                  retryable: err.retryable }, 'main');
      emit(errorEnvelope(callId, err), 1);
    } else {
      // We caught it, so we can describe it: a handled failure, not a crash.
      const message = err instanceof Error ? err.message : String(err);
      log.error({ msg: 'unhandled exception', message }, 'main');
      emit(errorEnvelope(callId, new LegoError('INTERNAL', message)), 1);
    }
  } finally {
    await app.close();
  }
}

// An unhandled rejection exits 1 -- the same code as a handled error. Always
// terminate explicitly so the app can tell a reported failure from a crash.
main().catch((err: unknown) => {
  process.stderr.write(`${err instanceof Error ? err.stack : String(err)}\n`);
  emit({
    contract: CONTRACT,
    callId: '',
    status: 'error',
    error: {
      code: 'INTERNAL',
      message: err instanceof Error ? err.message : String(err),
      retryable: false,
    },
  }, 1);
});
