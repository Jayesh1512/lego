import 'reflect-metadata';
import { NestFactory } from '@nestjs/core';
import { AppModule } from './app.module';
import { TaskService } from './service';
import { RequestEnvelope } from './envelope';
import { CONTRACT } from './module-id';

/**
 * The bridge between the NestJS container and the lego contract.
 *
 * Everything here is plumbing you should not need to touch. Put your logic in
 * service.ts. stdout is the response channel: log with process.stderr only, and
 * set process.exitCode instead of calling process.exit(), which truncates.
 */

function emit(envelope: unknown, exitCode: number): void {
  process.stdout.write(JSON.stringify(envelope) + '\n');
  process.exitCode = exitCode;
}

async function readStdin(): Promise<string> {
  // stdin is a stream. It can arrive in many chunks; read to EOF.
  const chunks: Buffer[] = [];
  for await (const chunk of process.stdin) chunks.push(chunk as Buffer);
  return Buffer.concat(chunks).toString('utf8');
}

async function main(): Promise<void> {
  const raw = await readStdin();

  let req: RequestEnvelope;
  try {
    req = JSON.parse(raw) as RequestEnvelope;
  } catch {
    emit({ contract: CONTRACT, callId: '', status: 'error',
           error: { code: 'BAD_ENVELOPE', message: 'stdin is not JSON',
                    retryable: false } }, 2);
    return;
  }

  const app = await NestFactory.createApplicationContext(AppModule, {
    logger: false,           // logs would go to stdout and corrupt the envelope
  });
  try {
    const service = app.get(TaskService);
    const res = await service.handle(req);
    emit(res, res.status === 'ok' ? 0 : 1);
  } finally {
    await app.close();
  }
}

// An unhandled rejection exits 1 -- the same code as a handled error. Always
// terminate explicitly so the app can tell a reported failure from a crash.
main().catch((err: unknown) => {
  process.stderr.write(`fatal: ${err instanceof Error ? err.stack : String(err)}\n`);
  emit({ contract: CONTRACT, callId: '', status: 'error',
         error: { code: 'INTERNAL', message: String(err), retryable: false } }, 1);
});
