import { createModel } from '../../adapter.mjs';
import { call, check, criticExample, criticExceptionCases, example, exceptionCases, same } from '../../suite.mjs';
import { createBloodModelClient } from '../client.mjs';

async function compare(client, request, expected, label) {
  let result;
  try {
    result = await client.run(request);
  } catch (error) {
    if (!expected.error) throw error;
    check(['INPUT_ERROR', 'MATHEMATICAL_ERROR'].includes(error.kind) &&
      error.code === expected.error && error.row === expected.row && error.col === expected.col,
    `${label}: unexpected error ${error.kind}/${error.code} at ${error.row},${error.col}`);
    return { error: error.code, row: error.row, col: error.col };
  } finally {
    const { live, pending, state } = client.status();
    check(live === 0 && pending === 0 && state === 'ready', `${label}: unsettled client`);
  }
  check(!expected.error, `${label}: expected rejection`);
  same(result, expected);
  return result;
}

export async function parity(wasmURL, cases) {
  delete window.workerResults;
  check(cases.length === 359, 'Incomplete parity corpus');
  const response = await fetch(wasmURL);
  check(response.ok, 'Failed to load direct adapter module');
  const model = await createModel(await response.arrayBuffer());
  const client = createBloodModelClient({ wasmURL });
  try {
    await client.warmup();
    const { generation } = client.status();
    const results = [];
    const fields = {};
    let errors = 0, ranked = 0;
    for (const [i, c] of cases.entries()) {
      // Restore non-finite tokens exactly as in the direct adapter suite.
      const request = { ...c, values: c.values.map(Number), weights: c.weights?.map(Number) };
      const expected = call(model, request);
      const result = await compare(client, request, expected, `case ${i}`);
      results.push(result);
      if (result.error) errors++;
      else {
        if (result.ranks) ranked++;
        for (const [key, vector] of Object.entries(result)) fields[key] = (fields[key] ?? 0) + vector.length;
      }
    }
    check(errors === 26 && ranked === 318, 'Unexpected parity coverage');
    const reference = call(model, example);
    const extra = exceptionCases();
    for (const [name, patch, error, row = -1, col = -1] of extra) {
      await compare(client, { ...example, ...patch }, { error, row, col }, name);
      await compare(client, example, reference, `recovery after ${name}`);
    }
    const criticReference = call(model, criticExample);
    check(criticReference.ranks.join() === '1,3,2', 'Critic direct ranking');
    await compare(client, criticExample, criticReference, 'critic example');
    const criticExtra = criticExceptionCases();
    for (const [name, patch, error, row = -1, col = -1] of criticExtra) {
      await compare(client, { ...criticExample, ...patch }, { error, row, col }, `critic ${name}`);
      await compare(client, criticExample, criticReference, `critic recovery after ${name}`);
    }
    const status = client.status();
    check(status.generation === generation, 'Unexpected restart during parity');
    // The driver passes this ordered array to parity.py for the independent
    // native Blood / Decimal checks, including the existing property tests.
    window.workerResults = results;
    return { count: results.length, errors, ranked, fields, recovered: extra.length,
      criticRecovered: criticExtra.length, status };
  } finally {
    client.dispose();
    model.dispose();
  }
}
