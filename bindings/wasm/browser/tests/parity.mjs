import { createModel } from '../../adapter.mjs';
import { call, check, criticExample, criticExceptionCases, example, exceptionCases, same,
  ahpWeightsExample, ahpWeightsExceptionCases, ahpInconsistentWeightsExample,
  ahpTopsisExample, ahpTopsisExceptionCases, ahpTopsisInconsistentExample
} from '../../suite.mjs';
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
  check(cases.length === 409, 'Incomplete parity corpus');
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
      const request = { ...c, values: c.values.map(Number) };
      if (c.op === 'ahp_topsis') {
        request.judgment = { ...c.judgment, values: c.judgment.values.map(Number) };
      } else if (c.op !== 'ahp_weights') {
        request.weights = c.weights?.map(Number);
      }
      const expected = call(model, request);
      const result = await compare(client, request, expected, `case ${i}`);
      results.push(result);
      if (result.error) errors++;
      else {
        if (result.ranks) ranked++;
        for (const [key, vector] of Object.entries(result)) {
          if (Array.isArray(vector)) fields[key] = (fields[key] ?? 0) + vector.length;
        }
      }
    }
    check(errors === 45 && ranked === 327, 'Unexpected parity coverage');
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
    const ahpWeightsReference = call(model, ahpWeightsExample);
    check(ahpWeightsReference.status === 'Passed' && ahpWeightsReference.iterations === 2,
      'AHP weights direct');
    await compare(client, ahpWeightsExample, ahpWeightsReference, 'ahp weights example');
    const ahpWeightsFailed = await compare(client,
      ahpInconsistentWeightsExample, call(model, ahpInconsistentWeightsExample), 'ahp failed diagnostics');
    check(ahpWeightsFailed.status === 'Failed' && typeof ahpWeightsFailed.consistency_ratio === 'number',
      'AHP failed diagnostics missing');
    const ahpWeightsExtra = ahpWeightsExceptionCases();
    for (const [name, patch, error, row = -1, col = -1] of ahpWeightsExtra) {
      await compare(client, { ...ahpWeightsExample, ...patch }, { error, row, col },
        `ahp weights ${name}`);
      await compare(client, ahpWeightsExample, ahpWeightsReference,
        `ahp weights recovery after ${name}`);
    }
    const ahpTopsisReference = call(model, ahpTopsisExample);
    check(ahpTopsisReference.ranks.join() === '2,1,2' && ahpTopsisReference.status === 'Passed',
      'AHP-TOPSIS direct');
    await compare(client, ahpTopsisExample, ahpTopsisReference, 'ahp topsis example');
    await compare(client, ahpTopsisInconsistentExample,
      call(model, ahpTopsisInconsistentExample), 'ahp topsis inconsistent');
    await compare(client, ahpTopsisExample, ahpTopsisReference, 'ahp topsis recovered');
    const ahpTopsisExtra = ahpTopsisExceptionCases();
    for (const [name, patch, error, row = -1, col = -1] of ahpTopsisExtra) {
      await compare(client, { ...ahpTopsisExample, ...patch }, { error, row, col },
        `ahp topsis ${name}`);
      await compare(client, ahpTopsisExample, ahpTopsisReference,
        `ahp topsis recovery after ${name}`);
    }
    const status = client.status();
    check(status.generation === generation, 'Unexpected restart during parity');
    // The driver passes this ordered array to parity.py for the independent
    // native Blood / Decimal checks, including the existing property tests.
    window.workerResults = results;
    return { count: results.length, errors, ranked, fields, recovered: extra.length,
      criticRecovered: criticExtra.length,
      ahpRecovered: ahpWeightsExtra.length + ahpTopsisExtra.length + 2, status };
  } finally {
    client.dispose();
    model.dispose();
  }
}
