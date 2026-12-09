import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const source=(await readFile(new URL("./worker.js",import.meta.url),"utf8"))
  .replace('import { DurableObject } from "cloudflare:workers";','class DurableObject {}');
const {Room,default:worker}=await import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"));
const host="a".repeat(64), guest="b".repeat(64), roomId="c".repeat(32);
function context(storage=new Map()){
  let tail=Promise.resolve();
  return {storage:{get:async k=>storage.get(k),put:async(k,v)=>storage.set(k,v)},
    blockConcurrencyWhile(fn){const run=tail.then(fn);tail=run.catch(()=>{});return run;}};
}
function req(route,key,data){
  return new Request("https://test.workers.dev/v1/"+roomId+"/"+route,
    {method:"POST",headers:{authorization:"Bearer "+key,"content-type":"application/json"},body:JSON.stringify(data)});
}
test("routing, opaque payload, authentication and eviction",async()=>{
  const storage=new Map(), ctx=context(storage);
  let room=new Room(ctx,{});
  const env={ROOMS:{idFromName:v=>v,get:id=>({fetch:r=>{assert.equal(id,roomId);return room.fetch(r)}})}};
  assert.equal((await worker.fetch(new Request("https://test.workers.dev/health"),env)).status,200);
  assert.equal((await worker.fetch(req("guest",guest,{box:"abc="}),env)).status,403);
  assert.equal((await worker.fetch(req("register",host,{guest_key:guest}),env)).status,200);
  assert.equal((await worker.fetch(req("register",guest,{guest_key:guest}),env)).status,403);
  assert.equal((await worker.fetch(req("guest","d".repeat(64),{box:"abc="}),env)).status,403);
  const pending=worker.fetch(req("guest",guest,{box:"abc="}),env);
  const message=await (await worker.fetch(req("host",host,{guest_key:guest,answer:null}),env)).json();
  assert.equal(message.request.payload.box,"abc=");
  const finish=worker.fetch(req("host",host,{guest_key:guest,answer:{id:message.request.id,box:"def="}}),env);
  const answer=await (await pending).json();
  assert.deepEqual(answer,{box:"def="});
  await finish;
  assert.equal(storage.size,1);
  assert.equal(JSON.stringify([...storage.values()]).includes("abc="),false);
  assert.equal(JSON.stringify([...storage.values()]).includes(host),false);
  room=new Room(context(storage),{});
  assert.equal((await worker.fetch(req("register",guest,{guest_key:guest}),env)).status,403);
  assert.equal((await worker.fetch(req("register",host,{guest_key:guest}),env)).status,200);
  assert.equal((await worker.fetch(req("delete",guest,{box:"abc="}),env)).status,403);
  assert.equal((await worker.fetch(req("delete",host,{box:"xyz="}),env)).status,200);
  room=new Room(context(storage),{});
  const notice=await (await worker.fetch(req("guest",guest,{box:"abc="}),env)).json();
  assert.deepEqual(notice,{deleted_box:"xyz="});
  assert.equal((await worker.fetch(req("register",host,{guest_key:guest}),env)).status,409);
});
