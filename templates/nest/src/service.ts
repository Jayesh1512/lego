/**
 * The domain. One class, one public method per op.
 *
 * Spec: spec/CONVENTIONS.md section 7.
 *
 * This is the only file you should need to change to make the module do its job. It
 * takes its collaborators through the constructor (NestJS injects them), depends only
 * on the abstract classes in ports.ts, and throws typed errors. It never touches
 * stdin, stdout, or the exit code.
 *
 * In a long-lived Nest app this service would be injected into a controller and called
 * thousands of times. In a lego module the container is bootstrapped, this method is
 * called once, and the container is closed. The DI graph is real either way, which is
 * the point: you can develop a module and promote it into a server without a rewrite.
 */
import { Inject, Injectable } from '@nestjs/common';
import { ClockPort } from './ports';
import { JsonLoggerService } from './log.service';
import { LegoError } from './errors';
import type { RunInput, RunOutput } from './wire';

@Injectable()
export class TaskService {
  constructor(
    @Inject(ClockPort) private readonly clock: ClockPort,
    private readonly log: JsonLoggerService,
  ) {}

  /** The 'run' op. Return the `output` object, or throw a LegoError. */
  async run(payload: RunInput): Promise<RunOutput> {
    this.log.log({ msg: 'run started', at: this.clock.nowIso() }, 'TaskService');

    // ---- do the work here ---------------------------------------------------
    const output: RunOutput = { ok: true };
    // -------------------------------------------------------------------------

    this.log.log({ msg: 'run finished' }, 'TaskService');
    return output;
  }
}

export { LegoError };
