'use strict';
const fs=require('node:fs'),path=require('node:path');
const root='/usr/local/lib/node_modules/npm/node_modules/tar';
const file=path.join(root,'package.json'),pkg=JSON.parse(fs.readFileSync(file));
if(pkg.version!=='8.0.5'||!pkg.exports?.['.']?.require?.default)throw Error('Unexpected tar version/exports');
fs.copyFileSync('/tmp/npm-tar-compat.cjs',path.join(root,'mango-node-streams.cjs'));
pkg.exports['.'].require.default='./mango-node-streams.cjs';
pkg.main='./mango-node-streams.cjs';
fs.writeFileSync(file,JSON.stringify(pkg,null,2)+'\n');
