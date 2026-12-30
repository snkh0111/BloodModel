import { ModelError } from '../adapter.mjs';

export const version = 1;

export function packet(type, { generation, requestId }, payload) {
  return { version, type, generation, requestId, ...payload };
}

export function validId(n) {
  return Number.isSafeInteger(n) && n > 0;
}

export function validEnvelope(data) {
  return data?.version === version && validId(data.generation) && validId(data.requestId);
}

export function wasmLocation(value, base, origin) {
  if (value instanceof URL) value = value.href;
  if (typeof value === 'string' && value.trim()) {
    try {
      const url = new URL(value, base);
      if (['http:', 'https:'].includes(url.protocol) && url.origin === origin &&
          !url.username && !url.password) return url.href;
    } catch { /* Invalid URL. */ }
  }
  throw failure('INPUT_ERROR', 'Expected a same-origin HTTP(S) wasmURL');
}

export function failure(kind, message = kind, model) {
  const error = model?.code === undefined ? new Error(message) :
    new ModelError(model.code, model.row, model.col);
  error.kind = kind;
  return error;
}

export function recoverable(kind) {
  return kind === 'INPUT_ERROR' || kind === 'MATHEMATICAL_ERROR' || kind === 'UNSUPPORTED_OPERATION';
}

export function modelKind(error) {
  if (!(error instanceof ModelError)) return 'WORKER_ERROR';
  if (error.code === 34) {
    if (error.stage === 'compile') return 'COMPILE_ERROR';
    if (error.stage === 'imports') return 'IMPORT_ERROR';
    return error.cause instanceof WebAssembly.RuntimeError ? 'TRAP' : 'ABI_MISMATCH';
  }
  if (error.code === 32 || error.code === 35) return 'ALLOCATION_ERROR';
  if (error.code === 33) return 'TRAP';
  if (error.code === 20) return 'UNSUPPORTED_OPERATION';
  if ([1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 14, 15, 16, 17, 21].includes(error.code)) {
    return 'MATHEMATICAL_ERROR';
  }
  return 'ABI_MISMATCH';
}

const workerKinds = new Set(['MATHEMATICAL_ERROR', 'UNSUPPORTED_OPERATION', 'ABI_MISMATCH',
  'LOAD_ERROR', 'COMPILE_ERROR', 'IMPORT_ERROR', 'WORKER_ERROR', 'UNAVAILABLE',
  'TRAP', 'ALLOCATION_ERROR', 'PROTOCOL_ERROR']);

export function decodeError(data) {
  if (!workerKinds.has(data?.kind) || typeof data.message !== 'string') return null;
  if (data.kind === 'UNSUPPORTED_OPERATION' &&
      (data.code !== 20 || data.row !== -1 || data.col !== -1)) return null;
  if (data.code !== undefined || data.kind === 'MATHEMATICAL_ERROR') {
    if (![data.code, data.row, data.col].every(Number.isSafeInteger)) return null;
    if (data.kind === 'MATHEMATICAL_ERROR' && modelKind(new ModelError(data.code)) !== data.kind) return null;
  }
  return failure(data.kind, data.message, data);
}

export function validResult(result, { fields, rows }) {
  if (!result || Object.keys(result).length !== Object.keys(fields).length) return false;
  for (const [name, count] of Object.entries(fields)) {
    const values = result[name];
    if (!Array.isArray(values) || values.length !== count) return false;
    for (const value of values) {
      if (!Number.isFinite(value) || (name === 'constant' && value !== 0 && value !== 1) ||
          (name === 'ranks' && (!Number.isInteger(value) || value < 1 || value > rows))) return false;
    }
  }
  return true;
}
