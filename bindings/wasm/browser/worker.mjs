import { createModel, ModelError } from '../adapter.mjs';
import { failure, modelKind, packet, recoverable, validEnvelope, wasmLocation } from './protocol.mjs';

let model, generation, lastRun = 0, closed = false;

function reply(type, ids, payload) {
  self.postMessage(packet(type, ids, { pages: model?.pages ?? 0, live: model?.live ?? 0, ...payload }));
}

function fail(ids, kind, cause) {
  if (closed) return;
  const error = { kind, message: kind };
  if (cause instanceof ModelError) {
    const { code, row, col } = cause;
    Object.assign(error, { code, row, col, message: cause.message });
  }
  reply('ERROR', ids ?? {}, { error });
  if (!recoverable(kind)) {
    closed = true;
    model?.dispose();
    self.close();
  }
}

async function load(url) {
  if (typeof globalThis.WebAssembly?.compile !== 'function' || typeof fetch !== 'function') {
    throw failure('UNAVAILABLE');
  }
  let bytes;
  try {
    const response = await fetch(url, { mode: 'same-origin', credentials: 'omit', redirect: 'error' });
    if (!response.ok || response.redirected) throw failure('LOAD_ERROR');
    bytes = await response.arrayBuffer();
  } catch {
    throw failure('LOAD_ERROR');
  }
  return createModel(bytes);
}

self.onmessageerror = () => fail({}, 'PROTOCOL_ERROR');
self.onmessage = async ({ data }) => {
  if (closed) return;
  if (!validEnvelope(data)) return fail(data, 'PROTOCOL_ERROR');
  try {
    if (data.type === 'INIT' && generation === undefined) {
      generation = data.generation;
      lastRun = data.requestId - 1; // A cold RUN shares the INIT request ID.
      const url = wasmLocation(data.wasmURL, self.location.href, self.location.origin);
      model = await load(url);
      if (closed) return model.dispose();
      return reply('READY', data);
    }
    if (data.type !== 'RUN' || !model || data.generation !== generation ||
        data.requestId <= lastRun || !data.request) return fail(data, 'PROTOCOL_ERROR');
    lastRun = data.requestId;
    const result = model.run(data.request);
    reply('RESULT', data, { result });
  } catch (error) {
    fail(data, error.kind === 'INPUT_ERROR' ? 'PROTOCOL_ERROR' : error.kind ?? modelKind(error), error);
  }
};
