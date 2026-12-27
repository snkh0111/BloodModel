// Test only: keep production initialization but substitute a bounded synchronous
// Wasm call for RUN. Its imported clock probe signals from *inside* the loop;
// it never yields to the Worker event queue or checks for cancellation.
import '../worker.mjs';

// (module (import "" "tick" (func (result i32)))
//   (func (export "run") (loop call 0 br_if 0)))
const loop = new WebAssembly.Module(Uint8Array.of(
  0, 97, 115, 109, 1, 0, 0, 0,
  1, 8, 2, 96, 0, 1, 127, 96, 0, 0,
  2, 9, 1, 0, 4, 116, 105, 99, 107, 0, 0,
  3, 2, 1, 1,
  7, 7, 1, 3, 114, 117, 110, 0, 1,
  10, 11, 1, 9, 0, 3, 64, 16, 0, 13, 0, 11, 11,
));
const receive = self.onmessage;
self.onmessage = event => {
  if (event.data.type !== 'RUN') return receive(event);
  const start = performance.now();
  let entered = false;
  function tick() {
    const elapsed = performance.now() - start;
    if (!entered && elapsed >= 10) {
      entered = true;
      self.postMessage({ test: 'inside-loop', requestId: event.data.requestId });
    }
    return elapsed < 10000;
  }
  new WebAssembly.Instance(loop, { '': { tick } }).exports.run();
  throw new Error('Synchronous load was not terminated');
};
