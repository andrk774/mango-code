'use strict';
const fs = require('node:fs');
const path = require('node:path');
const file = path.join(process.argv[2], 'package.json');
const pkg = JSON.parse(fs.readFileSync(file));
if (pkg.name !== 'npm' || pkg.version !== '12.2.3') throw Error('Unreviewed npm package');
const fixed = {tar:'8.1.5', glob:'15.0.0', minimatch:'11.0.10', 'postcss-selector-parser':'7.2.1'};
if (process.argv[3] === '--check') {
  const found = new Set();
  for (const relative of fs.readdirSync(path.dirname(file), {recursive:true})) {
    if (path.basename(relative) !== 'package.json') continue;
    const name = path.basename(path.dirname(relative));
    if (!Object.hasOwn(fixed, name)) continue;
    const info = JSON.parse(fs.readFileSync(path.join(path.dirname(file), relative)));
    if (info.name !== name || info.version !== fixed[name]) throw Error('Unexpected dependency in '+relative);
    found.add(name);
  }
  for (const key of Object.keys(fixed)) if (!found.has(key)) throw Error('Missing '+key);
} else {
  delete pkg.devDependencies;
  for (const [name,version] of Object.entries(fixed)) {
    if (Object.hasOwn(pkg.dependencies,name)) pkg.dependencies[name] = version;
  }
  pkg.overrides = {...pkg.overrides,...fixed};
  fs.writeFileSync(file, JSON.stringify(pkg));
}
