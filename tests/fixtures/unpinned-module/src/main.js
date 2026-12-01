#!/usr/bin/env node
const chunks = [];
process.stdin.on('data', (c) => chunks.push(c));
process.stdin.on('end', () => {
  let req = {};
  try { req = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}'); } catch { /* ignore */ }
  process.stdout.write(JSON.stringify({
    contract: '1.0', callId: req.callId || '', status: 'ok', output: {},
  }) + '\n');
  process.exitCode = 0;
});
