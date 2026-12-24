'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const path = require('node:path');
const promzard = require(path.resolve(process.argv[2], 'lib/index.js'));

test('npm init template accepts valid names and passes values unchanged', async () => {
  const result = await promzard.fromBuffer('module.exports = { name: project, value: $value }',
    { project: 'mango', $value: 'my project' });
  assert.deepEqual(result, { name: 'mango', value: 'my project' });
});
test('context keys must each be one identifier', async () => {
  for (const name of ['first-name', 'two words', '1key', '']) {
    await assert.rejects(promzard.fromBuffer('module.exports = {}', { [name]: 'sample' }),
      { message: 'Invalid template parameter name' });
  }
});
