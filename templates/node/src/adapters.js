// Concrete implementations of the ports.
// Spec: spec/CONVENTIONS.md section 7. The only layer allowed to touch the network,
// the disk, or the clock -- and therefore the only layer whose behaviour must match
// `effects` in lego.json.

class SystemClock {
  nowIso() {
    return new Date().toISOString();
  }
}

// A clock frozen at a chosen instant. Ships so tests do not reach for patching.
class FakeClock {
  constructor(fixed = '2026-01-01T00:00:00.000Z') {
    this.fixed = fixed;
  }

  nowIso() {
    return this.fixed;
  }
}

module.exports = { SystemClock, FakeClock };
