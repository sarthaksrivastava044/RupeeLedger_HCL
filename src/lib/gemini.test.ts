import test from 'node:test';
import assert from 'node:assert/strict';
import { extractGeminiError, runWithModelFallback } from './gemini.ts';

test('extractGeminiError unwraps nested JSON 503 UNAVAILABLE and 429 RESOURCE_EXHAUSTED errors cleanly', () => {
  const err503 = new Error(
    JSON.stringify({
      error: {
        code: 503,
        message: 'This model is currently experiencing high demand.',
        status: 'UNAVAILABLE',
      },
    })
  );
  const parsed503 = extractGeminiError(err503);
  assert.equal(parsed503.status, 503);
  assert.equal(parsed503.isTransient, true);
  assert.equal(parsed503.isQuota, false);
  assert.ok(!parsed503.message.startsWith('{'));

  const err429 = new Error(
    JSON.stringify({
      error: {
        code: 429,
        message: 'You exceeded your current quota.',
        status: 'RESOURCE_EXHAUSTED',
      },
    })
  );
  const parsed429 = extractGeminiError(err429);
  assert.equal(parsed429.status, 429);
  assert.equal(parsed429.isQuota, true);
  assert.ok(parsed429.message.includes('quota'));
});

test('runWithModelFallback falls back to secondary model on transient 503 and does not mask 403 permission errors', async () => {
  let primaryCalls = 0;
  let fallbackCalls = 0;
  const { result, usedFallback } = await runWithModelFallback(
    async () => {
      primaryCalls += 1;
      throw new Error(JSON.stringify({ error: { code: 503, status: 'UNAVAILABLE', message: 'Overloaded' } }));
    },
    async () => {
      fallbackCalls += 1;
      return 'ok-from-flash-lite';
    }
  );
  assert.equal(primaryCalls, 1);
  assert.equal(fallbackCalls, 1);
  assert.equal(usedFallback, true);
  assert.equal(result, 'ok-from-flash-lite');

  await assert.rejects(
    () =>
      runWithModelFallback(
        async () => {
          throw new Error(JSON.stringify({ error: { code: 403, status: 'PERMISSION_DENIED', message: 'Bad key' } }));
        },
        async () => 'should-not-run'
      ),
    /PERMISSION_DENIED/
  );
});
