import { layout, ModelError } from '../adapter.mjs';
import { decodeError, failure, packet, recoverable, validEnvelope, validResult, wasmLocation } from './protocol.mjs';

function checkTimeout(ms) {
  if (!Number.isInteger(ms) || ms < 1 || ms > 2147483647) {
    throw failure('INPUT_ERROR', 'timeoutMs must be a positive 32-bit signed integer');
  }
}

export function createBloodModelClient(options = {}) {
  if (!globalThis.document || !globalThis.location) throw failure('UNAVAILABLE');
  const wasmURL = wasmLocation(options?.wasmURL, document.baseURI, location.origin);
  const { timeoutMs = 30000 } = options;
  checkTimeout(timeoutMs);

  let worker, pending, disposed = false, generation = 0, sequence = 0, pages = 0, live = 0;

  function status() {
    const state = disposed ? 'disposed' : pending?.phase ?? (worker ? 'ready' : 'idle');
    return { state, generation, pending: pending ? 1 : 0, pages, live };
  }

  function messageError(event) {
    if (worker === event.currentTarget) fatal('PROTOCOL_ERROR');
  }

  function terminate() {
    const old = worker;
    worker = undefined;
    pages = live = 0;
    if (old) {
      old.onmessage = old.onerror = null;
      old.removeEventListener('messageerror', messageError);
      old.terminate();
    }
  }

  function finish(job, error, result) {
    if (job !== pending) return;
    pending = undefined;
    clearTimeout(job.timer);
    if (error && !recoverable(error.kind)) terminate();
    if (job.signal) EventTarget.prototype.removeEventListener.call(job.signal, 'abort', job.abort);
    if (error) job.reject(error);
    else job.resolve(result);
  }

  function fatal(kind) {
    if (pending) finish(pending, failure(kind));
    else terminate();
  }

  function sendRun(job) {
    job.phase = 'running';
    const { inputs, request } = job.frame;
    worker.postMessage(packet('RUN', job, { request }), inputs.map(a => a.buffer));
  }

  function receive(data) {
    const job = pending;
    if (!validEnvelope(data)) return fatal('PROTOCOL_ERROR');
    if (data.generation < generation || (data.generation === generation &&
        data.requestId < (job?.requestId ?? sequence + 1))) return;
    if (!job || data.generation !== generation || data.requestId !== job.requestId ||
        !Number.isSafeInteger(data.pages) || data.pages < 0 || data.pages > 65536 ||
        (data.live !== 0 && !(data.type === 'ERROR' && data.live === 1 && data.error?.kind === 'TRAP'))) {
      return fatal('PROTOCOL_ERROR');
    }
    if (performance.now() >= job.deadline) return fatal('TIMEOUT');
    pages = data.pages;
    live = data.live;
    if (data.type === 'ERROR') {
      const error = decodeError(data.error);
      if (!error || (recoverable(error.kind) && (job.phase !== 'running' ||
          error.row < -1 || error.row >= job.frame.errorRows ||
          error.col < -1 || error.col >= job.frame.errorCols))) {
        return fatal('PROTOCOL_ERROR');
      }
      return finish(job, error);
    }
    if (data.type === 'READY' && job.phase === 'initializing') {
      if (!job.frame) return finish(job);
      try { sendRun(job); }
      catch { fatal('WORKER_ERROR'); }
      return;
    }
    if (data.type === 'RESULT' && job.phase === 'running' && validResult(data.result, job.frame)) {
      return finish(job, null, data.result);
    }
    fatal('PROTOCOL_ERROR');
  }

  function start(job) {
    if (worker) return job.frame ? sendRun(job) : finish(job);
    if (typeof Worker !== 'function' || typeof globalThis.WebAssembly?.compile !== 'function') {
      return fatal('UNAVAILABLE');
    }
    job.generation = ++generation;
    const current = new Worker(new URL('./worker.mjs', import.meta.url), { type: 'module', credentials: 'omit' });
    worker = current;
    current.onerror = event => {
      event.preventDefault();
      if (worker === current) fatal('WORKER_ERROR');
    };
    current.addEventListener('messageerror', messageError);
    current.onmessage = ({ data }) => {
      if (worker !== current) return;
      try { receive(data); }
      catch { fatal('PROTOCOL_ERROR'); }
    };
    current.postMessage(packet('INIT', job, { wasmURL }));
  }

  function submit(run, request, opts = {}) {
    return new Promise((resolve, reject) => {
      if (disposed) return reject(failure('DISPOSED'));
      if (pending) return reject(failure('BUSY'));
      // Reserve the slot before touching caller getters. Cancellation can replace
      // this job synchronously, so only its owner may dispatch or settle it.
      const job = pending = { resolve, reject, generation, requestId: ++sequence,
        phase: worker ? 'running' : 'initializing' };
      const begin = performance.now();
      try {
        if (!opts || typeof opts !== 'object') throw failure('INPUT_ERROR');
        const { signal, timeoutMs: ms = timeoutMs } = opts;
        checkTimeout(ms);
        if (pending !== job) return;
        if (signal !== undefined) {
          if (!(signal instanceof AbortSignal)) throw failure('INPUT_ERROR');
          if (signal.aborted) return finish(job, failure('CANCELLED'));
          if (pending !== job) return;
          job.abort = () => finish(job, failure('CANCELLED'));
          EventTarget.prototype.addEventListener.call(signal, 'abort', job.abort, { once: true });
          job.signal = signal;
        }
        job.deadline = begin + ms;
        job.timer = setTimeout(() => finish(job, failure('TIMEOUT')), ms);
        if (run) job.frame = layout(request);
      } catch (error) {
        const model = error instanceof ModelError ? error : new ModelError(30);
        const kind = (model.code >= 40 && model.code <= 52) || [5, 6, 7, 21].includes(model.code)
          ? 'MATHEMATICAL_ERROR' : 'INPUT_ERROR';
        return finish(job, failure(kind, undefined, model));
      }
      if (pending !== job) return;
      if (performance.now() >= job.deadline) return fatal('TIMEOUT');
      try { start(job); }
      catch { finish(job, failure('WORKER_ERROR')); }
    });
  }

  return Object.freeze({
    warmup: opts => submit(false, undefined, opts),
    run: (request, opts) => submit(true, request, opts),
    status,
    cancel() {
      if (!pending) return false;
      fatal('CANCELLED');
      return true;
    },
    dispose() {
      disposed = true;
      fatal('DISPOSED');
    },
  });
}
