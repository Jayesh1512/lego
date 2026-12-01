#!/usr/bin/env node
// Deliberately wrong: assumes the whole request arrives in one 'data' event.
process.stdin.once('data', (chunk) => {
  let req;
  try {
    req = JSON.parse(chunk.toString());
  } catch (e) {
    process.stderr.write('parse failed: ' + e.message + '\n');
    process.exitCode = 1;
    return;
  }
  process.stdout.write(JSON.stringify({
    contract: '1.0', callId: req.callId || '', status: 'ok', output: {},
  }) + '\n');
  process.exitCode = 0;
});
