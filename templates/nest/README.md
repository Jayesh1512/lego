# NestJS module template

This template uses a full NestJS application container for a program that runs once
and exits. That is a deliberate choice with a measurable cost, so know the numbers
before you build a graph out of these.

## Why it exists

DI, providers and the module graph are real. A service you write here can be lifted
into a long-lived Nest server later without being rewritten — the module is a
promotion path, not a dead end. If you already run NestJS for your apps, one mental
model is worth something.

## What it costs

Measured on an M-series Mac, same trivial work, median of 12 runs:

| Implementation | Per call | Dependencies | Build step |
|---|---|---|---|
| NestJS standalone | **140 ms** | 17 MB `node_modules` | yes (`tsc`) |
| plain Node | 40 ms | none | none |
| Bun | 15 ms | none | none |

NestJS costs about **+100 ms per call, 3.5x plain Node**, because the container is
bootstrapped and torn down for every single invocation.

That fixed cost matters in proportion to how long your module actually works:

| Module's own work | NestJS overhead | Total ratio |
|---|---|---|
| 10 ms (a transform) | +100 ms | **11x slower** |
| 1 s (a network call) | +100 ms | 10% slower |
| 5 s (an LLM call) | +100 ms | 2% slower |

So: for heavy modules — LLM calls, crawls, enrichment — NestJS is nearly free. For a
20-step graph of trivial transforms it turns 0.8 s of overhead into 2.8 s.

## Build required

`command` points at `dist/main.js`, so a fresh clone must be built:

```bash
npm install
npm run build
python3 <framework>/tools/lego_conform.py .
```

A plain Node or Python module runs straight from a clone with no install. That is
the one genuine plug-and-play difference, and it is why `--lang node` still exists.

## What is already handled for you

`src/main.ts` is plumbing — leave it alone. It reads stdin to EOF (a single-chunk
reader breaks past 64 KiB), sets `process.exitCode` instead of `process.exit()`
(which truncates piped stdout), disables the Nest logger (it would write to stdout
and corrupt the envelope), and closes the container in a `finally`.

Put your logic in `src/service.ts`. Everything else conforms already.
