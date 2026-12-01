/**
 * Concrete implementations of the ports.
 *
 * Spec: spec/CONVENTIONS.md section 7. The only layer allowed to touch the network,
 * the disk, or the clock -- and therefore the only layer whose behaviour must match
 * `effects` in lego.json.
 */
import { Injectable } from '@nestjs/common';
import { ClockPort } from './ports';

@Injectable()
export class SystemClock implements ClockPort {
  nowIso(): string {
    return new Date().toISOString();
  }
}

/** A clock frozen at a chosen instant. Tests bind this instead of SystemClock. */
export class FakeClock implements ClockPort {
  constructor(private readonly fixed = '2026-01-01T00:00:00.000Z') {}

  nowIso(): string {
    return this.fixed;
  }
}
