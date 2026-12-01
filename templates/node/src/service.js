// The domain. One class, one public method per op.
// Spec: spec/CONVENTIONS.md section 7.
//
// This is the only file you should need to change to make the module do its job. It
// receives its collaborators already constructed, depends only on the shapes in
// ports.js, and throws typed errors. It never touches stdin, stdout, or the exit code.

const { LegoError } = require('./errors');

class TaskService {
  /**
   * @param {import('./ports').ServiceDeps} deps
   */
  constructor({ clock, log }) {
    this.clock = clock;
    this.log = log;
  }

  /**
   * The 'run' op. Return the `output` object, or throw a LegoError.
   * @param {import('./wire').RunInput} payload
   * @returns {Promise<import('./wire').RunOutput>}
   */
  async run(payload) {
    this.log.info('run started', { at: this.clock.nowIso() });

    // ---- do the work here -------------------------------------------------
    /** @type {import('./wire').RunOutput} */
    const output = { ok: true };
    // -----------------------------------------------------------------------

    this.log.info('run finished');
    return output;
  }
}

module.exports = { TaskService, LegoError };
