'use strict';
// npm 12 calls promzard for init. Keep template code separate from parameter names.
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(process.argv[2]);
const file = path.join(root, 'lib/index.js');
const source = fs.readFileSync(file, 'utf8');
const hash = text => createHash('sha256').update(text).digest('hex');
if (JSON.parse(fs.readFileSync(path.join(root, 'package.json'))).version !== '4.0.0' ||
    hash(source) !== '4d15120547acffc5d1d453e1630167677b9c2d732de4bacc33d902b5242710a0') {
  throw Error('Unreviewed promzard version or source');
}
const start = source.indexOf('    const body = `(function(');
const end = source.indexOf('    this.#ctx.res = mod.exports', start);
if (start < 0 || end <= start) throw Error('Expected template runner not found');
const fixed = source.slice(0,start).replace('runInThisContext', 'compileFunction') + [
  '    const names = Object.keys(this.#ctx)',
  '    if (!names.every(name => /^[A-Za-z_$][A-Za-z0-9_$]*$/.test(name))) {',
  "      throw new TypeError('Invalid template parameter name')",
  '    }',
  '    const run = compileFunction(String(files[this.#file]), names, { filename: this.#file })',
  '    run.apply(this.#ctx, names.map(name => this.#ctx[name]))',
  '',
].join('\n') + source.slice(end);
fs.writeFileSync(file, fixed);
console.log('Patched promzard source SHA-256', hash(fixed));
