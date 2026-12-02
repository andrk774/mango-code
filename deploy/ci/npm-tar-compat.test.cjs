'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {finished}=require('node:stream/promises');
const tar=require('/usr/local/lib/node_modules/npm/node_modules/tar');
test('npm stream pack/list/extract preserves bytes and content callbacks',async()=>{
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'mango-tar-'));
 try{
  await fs.mkdir(path.join(root,'in'));await fs.mkdir(path.join(root,'out'));
  const data=Buffer.alloc(1024*1024,42);await fs.writeFile(path.join(root,'in/data.bin'),data);
  const archive=await tar.c({cwd:path.join(root,'in'),gzip:true},['data.bin']).concat();
  let seen;const listing=tar.t({onentry:async entry=>{assert.equal(entry.path,'data.bin');seen=await entry.concat();}});
  const listed=finished(listing);listing.end(archive);await listed;assert.deepEqual(seen,data);
  const extractor=tar.x({cwd:path.join(root,'out')});const extracted=finished(extractor);extractor.end(archive);await extracted;
  assert.deepEqual(await fs.readFile(path.join(root,'out/data.bin')),data);
  const entries=[];const meta=tar.t({onentry:entry=>entries.push(entry.path)});const done=finished(meta);meta.end(archive);await done;assert.deepEqual(entries,['data.bin']);
 }finally{await fs.rm(root,{recursive:true,force:true});}
});
test('stream extraction rejects traversal and propagates errors',async()=>{
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'mango-tar-bad-'));
 try{
  await fs.mkdir(path.join(root,'out'));
  const block=Buffer.alloc(512);new tar.Header({path:'../escape.txt',size:1,type:'File',mode:0o600}).encode(block);
  const extractor=tar.x({cwd:path.join(root,'out'),strict:true});const done=finished(extractor);
  extractor.end(Buffer.concat([block,Buffer.from('x'),Buffer.alloc(1535)]));
  await assert.rejects(done);await assert.rejects(fs.stat(path.join(root,'escape.txt')),{code:'ENOENT'});
 }finally{await fs.rm(root,{recursive:true,force:true});}
});
