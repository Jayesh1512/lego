/**
 * Interfaces the domain needs from the outside world.
 *
 * Spec: spec/CONVENTIONS.md section 7. TypeScript has interfaces, and NestJS needs a
 * runtime token, so each port is an abstract class: it is both the type the service
 * depends on and the DI token the container resolves. No implementations here.
 */

export abstract class ClockPort {
  /** Current UTC time, RFC 3339 with a Z suffix. */
  abstract nowIso(): string;
}

export abstract class HttpPort {
  abstract getJson(url: string): Promise<Record<string, unknown>>;
}
