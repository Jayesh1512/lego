import { Injectable } from '@nestjs/common';
import { RequestEnvelope, ResponseEnvelope } from './envelope';
import { CONTRACT, MODULE_ID } from './module-id';

/**
 * The work lives here, as a normal Nest provider.
 *
 * In a long-lived Nest app this service would be injected into a controller and
 * called thousands of times. In a lego module the container is bootstrapped,
 * this method is called once, and the container is closed. The DI graph is real
 * either way, which is the point: you can develop a module and promote it into
 * a server without rewriting it.
 */
@Injectable()
export class TaskService {
  async handle(req: RequestEnvelope): Promise<ResponseEnvelope> {
    const callId = req.callId ?? '';

    if (req.moduleId !== MODULE_ID) {
      return this.fail(callId, 'MODULE_ID_MISMATCH',
        `this is ${MODULE_ID}, was addressed as ${String(req.moduleId)}`);
    }
    if ((req.op ?? 'run') !== 'run') {
      return this.fail(callId, 'UNKNOWN_OP', `no such op: ${String(req.op)}`);
    }

    const input = req.input ?? {};

    // ---- do the work here --------------------------------------------------
    const output: Record<string, unknown> = { ok: true };
    // ------------------------------------------------------------------------

    return { contract: CONTRACT, callId, status: 'ok', output };
  }

  private fail(callId: string, code: string, message: string,
               retryable = false): ResponseEnvelope {
    return { contract: CONTRACT, callId, status: 'error',
             error: { code, message, retryable } };
  }
}
