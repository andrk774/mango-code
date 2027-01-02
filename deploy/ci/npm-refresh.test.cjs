'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const vm = require('node:vm');

for (const paths of [path.posix, path.win32]) {
  test('verify nested dependencies with separator '+paths.sep, () => {
    const versions = {tar:'8.1.5', glob:'15.0.0', minimatch:'11.0.10', 'postcss-selector-parser':'7.2.1'};
    const files = new Map([['package.json',{name:'npm',version:'12.2.3'}]]);
    for (const [name,version] of Object.entries(versions)) {
      files.set(paths.join('node_modules',name,'package.json'), {name,version});
    }
    const disk = {
      readdirSync: () => Array.from(files.keys()),
      readFileSync: file => JSON.stringify(files.get(paths.relative('root',file)))
    };
    const script = fs.readFileSync(path.join(__dirname,'npm-refresh.cjs'),'utf8');
    const check = () => vm.runInNewContext(script, {
      process: {argv:['node','npm-refresh.cjs','root','--check']},
      require: name => ({'node:fs':disk, 'node:path':paths})[name]
    });
    check();
    files.set(paths.join('node_modules','tar','node_modules','glob','package.json'), {name:'glob',version:'0.1.0'});
    assert.throws(check,/Unexpected dependency/);
  });
}
