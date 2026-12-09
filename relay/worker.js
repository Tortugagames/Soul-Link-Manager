// Soul Link Manager free-tier relay. No persistent game data and no logs.
// The local host remains authoritative. Deploy ONLY on Workers Free.
import { DurableObject } from "cloudflare:workers";

const MAX = 3 * 1024 * 1024;
const HEX = /^[0-9a-f]{64}$/;
const ID = /^[0-9a-f]{32}$/;
const json = (body, status = 200) => Response.json(body, {status, headers:{"Cache-Control":"no-store"}});
const wait = (ms) => new Promise(resolve => setTimeout(resolve, ms));
function equal(a,b) {
  if(typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff=0; for(let i=0;i<a.length;i++) diff |= a.charCodeAt(i)^b.charCodeAt(i);
  return diff===0;
}
async function body(req) {
  const size=Number(req.headers.get("content-length")||0);
  if(size>MAX) throw Error("too large");
  const reader=req.body?.getReader();
  if(!reader) throw Error("missing body");
  let length=0; const chunks=[];
  while(true){const {done,value}=await reader.read();if(done)break;length+=value.length;
    if(length>MAX){await reader.cancel();throw Error("too large");}chunks.push(value);}
  const raw=new Uint8Array(length);let off=0;
  for(const chunk of chunks){raw.set(chunk,off);off+=chunk.length;}
  const value=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));
  if(!value||typeof value!=="object"||Array.isArray(value))throw Error("invalid body");
  return value;
}
export default {
  async fetch(req,env) {
    const path=new URL(req.url).pathname;
    if(req.method==="GET"&&path==="/health")return json({service:"soul-link-relay",protocol:1});
    const m=/^\/v1\/([0-9a-f]{32})\/(register|host|guest|delete)$/.exec(path);
    if(!m||req.method!=="POST")return json({error:"not found"},404);
    return env.ROOMS.get(env.ROOMS.idFromName(m[1])).fetch(req);
  }
};
export class Room extends DurableObject {
  constructor(ctx,env) {
    super(ctx,env);this.host=null;this.guest=null;this.last=0;this.pending=null;this.polling=false;
    this.roomContext=ctx;this.deleted=null;
    ctx.blockConcurrencyWhile(async()=>{const auth=await ctx.storage.get("auth");if(auth){this.host=auth.host;this.guest=auth.guest;}this.deleted=await ctx.storage.get("deleted")||null;});
  }
  async fetch(req) {
    const path=new URL(req.url).pathname.split("/").pop();
    const key=(req.headers.get("authorization")||"").replace(/^Bearer /,"");
    if(!HEX.test(key))return json({error:"unauthorized"},403);
    let data;try{data=await body(req);}catch{return json({error:"invalid request"},400);}
    const digest=async value=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(value))),b=>b.toString(16).padStart(2,"0")).join("");
    const fingerprint=await digest(key);
    if(path==="delete"){
      if(!this.host||!equal(this.host,fingerprint))return json({error:"unauthorized"},403);
      if(typeof data.box!=="string"||data.box.length>4096||!/^[A-Za-z0-9_=-]+$/.test(data.box))return json({error:"invalid notice"},400);
      await this.roomContext.blockConcurrencyWhile(async()=>{
        if(!this.deleted){await this.roomContext.storage.put("deleted",data.box);this.deleted=data.box;}
        if(this.pending&&!this.pending.answer)this.pending.answer={id:this.pending.id,deleted_box:this.deleted};
      });
      return json({ok:true});
    }
    if(path==="register"||path==="host"){
      if(!HEX.test(data.guest_key))return json({error:"invalid key"},400);
      const guestFingerprint=await digest(data.guest_key);
      // Initial enrollment is atomic; subsequent object evictions retain only credential digests.
      const allowed=await this.roomContext.blockConcurrencyWhile(async()=>{
        if(this.host)return equal(this.host,fingerprint)&&equal(this.guest,guestFingerprint);
        await this.roomContext.storage.put("auth",{host:fingerprint,guest:guestFingerprint});
        this.host=fingerprint;this.guest=guestFingerprint;return true;
      });
      if(!allowed)return json({error:"unauthorized"},403);
      if(this.deleted)return json({error:"deleted"},409);
      this.last=Date.now();
      if(path==="register")return json({ok:true});
      if(this.polling)return json({error:"host busy"},409);
      const a=data.answer;
      if(a&&this.pending&&a.id===this.pending.id&&this.pending.sent&&!this.pending.answer&&typeof a.box==="string"&&a.box.length<=MAX-256){
        this.pending.answer=a;
      }
      this.polling=true;
      try{
        const until=Date.now()+6500;
        while(Date.now()<until){
          if(this.pending&&!this.pending.sent){
            this.pending.sent=true;
            return json({request:{id:this.pending.id,payload:this.pending.payload}});
          }
          await wait(100);
        }
        return json({request:null});
      }finally{this.polling=false;this.last=Date.now();}
    }
    if(path!=="guest"||!this.guest||!equal(this.guest,fingerprint))return json({error:"host unavailable"},403);
    if(this.deleted)return json({deleted_box:this.deleted});
    if(Date.now()-this.last>20000)return json({error:"host offline"},409);
    if(this.pending)return json({error:"request in flight"},409);
    if(typeof data.box!=="string"||data.box.length>MAX-256||!/^[A-Za-z0-9_=-]+$/.test(data.box))return json({error:"invalid encrypted payload"},400);
    const id=crypto.randomUUID().replaceAll("-","");
    const item={id,payload:data,sent:false,answer:null};this.pending=item;
    try{
      const until=Date.now()+12000;
      while(Date.now()<until){
        if(item.answer){
          const {id:ignored,...result}=item.answer;
          return json(result);
        }
        await wait(100);
      }
      return json({error:"host timeout"},409);
    }finally{if(this.pending===item)this.pending=null;}
  }
}
