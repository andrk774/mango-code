'use strict';
// npm 12 uses Node streams; tar 8 uses Web streams and async input iterators.
// Adapt transport only. All archive parsing, path checks and extraction remain
// in tar 8. No fallback to vulnerable tar 7.
const tar=require('./dist/commonjs/server/index.min.js');
const {Readable,Writable,PassThrough}=require('node:stream');
const {finished}=require('node:stream/promises');
function concat(stream){
  stream.concat=async()=>{const chunks=[];for await(const chunk of stream)chunks.push(Buffer.from(chunk));return Buffer.concat(chunks);};
  return stream;
}
function create(options,files){
  const result=tar.create(options,files);
  return result?.getReader?concat(Readable.fromWeb(result)):result;
}
function entryOptions(options={}){
  const handler=options.onEntry||options.onentry||options.onReadEntry;
  if(!handler)return options;
  return {...options,onEntry:async entry=>{
    const view=concat(Readable.fromWeb(entry.body));
    for(const key of ['path','type','size','mode','uid','gid','mtime','linkpath'])view[key]=entry[key];
    const done=finished(view);
    try{
      const result=handler(view);
      // Metadata-only npm callbacks need no content, but the parser must drain it.
      if(view.readableFlowing===null&&!view.listenerCount('readable'))view.resume();
      await Promise.all([done,result]);
    }catch(error){view.destroy(error);await done.catch(()=>{});throw error;}
  }};
}
function incoming(operation,options={},files){
  const opt=entryOptions(options);
  if(opt.file||opt.input)return operation(opt,files);
  const input=new PassThrough();
  let output;
  const complete=operation({...opt,input},files);
  output=new Writable({
    write(chunk,encoding,callback){input.write(chunk,encoding,callback);},
    final(callback){input.end();complete.then(()=>{callback();output.emit('end');},callback);},
    destroy(error,callback){input.destroy(error);callback(error);}
  });
  complete.catch(error=>output.destroy(error));
  return output;
}
const extract=(options,files)=>incoming(tar.extract,options,files);
const list=(options,files)=>incoming(tar.list,options,files);
module.exports={...tar,c:create,create,x:extract,extract,t:list,list};
