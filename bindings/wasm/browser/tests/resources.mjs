import { createModel } from '../../adapter.mjs';
import { call, check, criticExample, example, manual, matrix, same } from '../../suite.mjs';
import { createBloodModelClient } from '../client.mjs';

const invalid = { ...example, values: Array(6).fill(1) };
const now = () => performance.now();

function sample(...clients) {
  const states = clients.map(client => client.status());
  return {
    active: states.filter(s => !['idle', 'disposed'].includes(s.state)).length,
    pending: states.reduce((n, s) => n + s.pending, 0),
    live: states.reduce((n, s) => n + s.live, 0),
    pages: states.reduce((n, s) => n + s.pages, 0),
  };
}

function settled(client) {
  const s = client.status();
  check(s.state === 'ready' && s.pending === 0 && s.live === 0 && s.pages > 0, 'Unsettled Worker');
  return s;
}

async function batch(client, requests, expected, rounds) {
  const warm = settled(client);
  let elapsedMs = 0, errors = 0, peakPages = warm.pages, peakPending = 0;
  for (let i = 0; i < rounds; i++) {
    for (const [j, request] of requests.entries()) {
      const start = now();
      const promise = client.run(request);
      peakPending = Math.max(peakPending, client.status().pending);
      if (expected[j].error) {
        try {
          await promise;
          throw new Error('Expected request failure');
        } catch (e) {
          if (e.kind !== 'MATHEMATICAL_ERROR' || e.code !== expected[j].error ||
              e.row !== expected[j].row || e.col !== expected[j].col) throw e;
          errors++;
        }
        elapsedMs += now() - start;
      } else {
        const result = await promise;
        elapsedMs += now() - start;
        same(result, expected[j]);
      }
      const s = settled(client);
      check(s.generation === warm.generation, 'Unexpected Worker restart');
      peakPages = Math.max(peakPages, s.pages);
    }
  }
  const calls = rounds * requests.length;
  check(peakPages === warm.pages && peakPending === 1, 'Unbounded batch resources');
  return { calls, errors, elapsedMs, meanMs: elapsedMs / calls, peakPending,
    warmPages: warm.pages, peakPages, ...sample(client) };
}

async function responsiveness(client, request, expected) {
  const start = now();
  let lastFrame = start, lastTick = start, maxFrameMs = 0, maxTickMs = 0;
  let frames = 0, ticks = 0, clicks = 0, calls = 0, frame;
  function animate() {
    const time = now();
    maxFrameMs = Math.max(maxFrameMs, time - lastFrame);
    lastFrame = time;
    frames++;
    frame = requestAnimationFrame(animate);
  }
  function click(event) { if (event.isTrusted) clicks++; }
  const timer = setInterval(() => {
    const time = now();
    maxTickMs = Math.max(maxTickMs, time - lastTick);
    lastTick = time;
    ticks++;
  }, 16);
  frame = requestAnimationFrame(animate);
  window.addEventListener('click', click, true);
  window.measuring = true;
  try {
    const warm = settled(client);
    do {
      same(await client.run(request), expected);
      const s = settled(client);
      check(s.pages === warm.pages && s.generation === warm.generation, 'Unstable load');
      calls++;
    } while (now() - start < 1500);
    const end = now();
    check(frames > 1 && ticks > 1 && clicks > 0, `No UI progress: ${frames}/${ticks}/${clicks}`);
    return { calls, elapsedMs: end - start, frames, ticks, clicks,
      maxFrameMs: Math.max(maxFrameMs, end - lastFrame), maxTickMs: Math.max(maxTickMs, end - lastTick) };
  } finally {
    window.measuring = false;
    window.removeEventListener('click', click, true);
    cancelAnimationFrame(frame);
    clearInterval(timer);
  }
}

async function churn(wasmURL, client, large, reference, weighted) {
  const start = now();
  const cycles = 10;
  let concurrent;
  for (let i = 0; i < cycles; i++) {
    const before = settled(client);
    const pending = client.run(large);
    check(client.cancel(), 'Cancellation was ignored');
    await pending.then(() => { throw new Error('Cancelled request succeeded'); }, e => {
      if (e.kind !== 'CANCELLED') throw e;
    });
    const idle = sample(client);
    check(!idle.active && !idle.pending && !idle.live, 'Cancelled Worker retained');
    same(await client.run(example), reference);
    check(settled(client).generation > before.generation, 'Worker was not rebuilt');

    const other = createBloodModelClient({ wasmURL });
    try {
      await other.warmup();
      const both = Promise.all([client.run(example), other.run(manual)]);
      concurrent = sample(client, other);
      const [a, b] = await both;
      check(concurrent.active === 2 && concurrent.pending === 2, 'Expected independent Workers');
      same(a, reference);
      same(b, weighted);
      settled(other);
    } finally {
      other.dispose();
    }
    const disposed = sample(other);
    check(other.status().state === 'disposed' && !disposed.pending && !disposed.live, 'Incomplete disposal');
    same(await client.run(example), reference);
    settled(client);
  }
  return { cycles, elapsedMs: now() - start, concurrent, survivor: sample(client) };
}

export async function resources(wasmURL) {
  const client = createBloodModelClient({ wasmURL });
  const metrics = { initial: sample(client) };
  let direct;
  try {
    let start = now();
    await client.warmup();
    metrics.initMs = now() - start;
    metrics.warm = settled(client);
    start = now();
    const first = await client.run(example);
    metrics.firstMs = now() - start;
    const response = await fetch(wasmURL);
    check(response.ok, 'Direct Wasm load failed');
    direct = await createModel(await response.arrayBuffer());
    const reference = call(direct, example);
    const weighted = call(direct, manual);
    same(first, reference);
    metrics.success = await batch(client, [example], [reference], 1000);
    const failure = call(direct, invalid);
    metrics.alternating = await batch(client, [invalid, example], [failure, reference], 1000);
    metrics.failures = await batch(client, [invalid], [failure], 1000);
    same(await client.run(example), reference);

    metrics.shapes = [];
    const requests = [example, matrix(10, 5), matrix(100, 10), matrix(1000, 10),
      matrix(195, 512), matrix(250, 400), matrix(10000, 10)];
    const expected = [];
    for (const request of requests) {
      const { rows, cols } = request;
      const result = call(direct, request);
      expected.push(result);
      start = now();
      const warmup = await client.run(request);
      const firstMs = now() - start;
      same(warmup, result);
      const subsequent = await batch(client, [request], [result], 10);
      let directMs = 0;
      for (let i = 0; i < subsequent.calls; i++) {
        start = now();
        const actual = call(direct, request);
        directMs += now() - start;
        same(actual, result);
      }
      metrics.shapes.push({ rows, cols, firstMs, directMeanMs: directMs / subsequent.calls, ...subsequent });
    }
    metrics.switching = await batch(client, requests, expected, 10);
    const criticRef = call(direct, criticExample);
    const criticInvalid = { ...criticExample, values: [0, 0, 50, 50, 100, 100], directions: [0, 0] };
    const criticFailure = call(direct, criticInvalid);
    metrics.criticSuccess = await batch(client, [criticExample], [criticRef], 500);
    metrics.criticErrors = await batch(client, [criticInvalid, criticExample],
      [criticFailure, criticRef], 100);
    metrics.criticPerformance = [];
    for (const [rows, cols] of [[10, 5], [100, 10], [1000, 10], [10000, 10], [195, 512]]) {
      const request = { ...matrix(rows, cols), op: 'critic_topsis' };
      const result = call(direct, request);
      same(await client.run(request), result);
      const begin = now();
      same(await client.run(request), result);
      const workerMs = now() - begin;
      metrics.criticPerformance.push({ rows, cols, workerMs, ...settled(client) });
    }
    const large = requests.at(-1);
    metrics.responsiveness = await responsiveness(client, large, expected.at(-1));
    metrics.churn = await churn(wasmURL, client, large, reference, weighted);
  } finally {
    direct?.dispose();
    client.dispose();
  }
  metrics.final = sample(client);
  check(!metrics.final.active && !metrics.final.pending && !metrics.final.live, 'Worker still active');
  return metrics;
}
