// Interfaces the domain needs from the outside world.
// Spec: spec/CONVENTIONS.md section 7.
//
// JavaScript has no interfaces, so these are JSDoc typedefs: documentation that an
// editor can check and that a TypeScript migration can adopt directly. No runtime
// code belongs in this file.

/**
 * @typedef {Object} ClockPort
 * @property {() => string} nowIso  Current UTC time, RFC 3339 with a Z suffix.
 */

/**
 * @typedef {Object} HttpPort
 * @property {(url: string) => Promise<object>} getJson  GET and decode JSON.
 */

/**
 * What the service is constructed with. Adding a collaborator means adding a field
 * here and an adapter in adapters.js -- never importing a concrete library into
 * service.js.
 * @typedef {Object} ServiceDeps
 * @property {ClockPort} clock
 * @property {import('./log').Logger} log
 */

module.exports = {};
