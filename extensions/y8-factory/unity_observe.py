"""Attach a separate WASM global to proven instruction offsets without modifying game memory."""
import hashlib
import subprocess
from unity_flash import WABT, leb, take, section, wasm_sections

EXPORT=b"__harbor_round_observation"
CAPTURE="""(() => {
  let observation;
  for (const key of ["instantiate","instantiateStreaming"]) {
    const original=WebAssembly[key];
    if(!original)continue;
    WebAssembly[key]=async function(...args){
      const result=await original.apply(this,args);
      const candidate=(result.instance??result).exports?.__harbor_round_observation;
      if(candidate)observation=candidate;
      return result;
    };
  }
  Object.defineProperty(window,"__harborReadRound",{value:()=>observation?.value});
})()"""
READER="""() => {
  const raw=window.__harborReadRound?.();
  return raw===undefined?null:{engine:"unity",scene:raw===0?"menu":"round",score:Number(raw===2),raw};
}"""

def freeze_engine_seed(wasm):
    # Unity xorshift128 constructor stores its four defaults, then mixes host entropy.
    # Preserve those defaults by discarding only the argument to this optional reseed.
    pattern=bytes.fromhex("22 00 42 e6 92 9e e0 f6 e7 b2 a5 f1 00 37 02 08 20 00 42 80 80 80 80 10 37 02 00 20 00 10")
    if wasm.count(pattern)!=1:raise ValueError("Unique Unity RNG initializer not found")
    site=wasm.index(pattern)+len(pattern)-1
    target,end=take(wasm,site+1)
    if wasm[end]!=0x41:raise ValueError("Unexpected RNG constructor tail")
    _,tail=take(wasm,end+1)
    if wasm[tail:tail+6]!=bytes.fromhex("20 00 36 02 00 0b"):raise ValueError("Missing engine RNG publication")
    observed=wasm[:site]+bytes([0x1a])+bytes([0x01])*(end-site-1)+wasm[end:]
    return observed,dict(rng="Unity xorshift128 engine defaults",site=site,entropy_initializer=target)

def instrument(original, plan, fixed_seed=False):
    wasm=original.read_bytes()
    if hashlib.sha256(wasm).hexdigest()!=plan["wasm_sha256"]:raise ValueError("Event evidence build mismatch")
    seed_info=None
    if fixed_seed:wasm,seed_info=freeze_engine_seed(wasm)
    listing=subprocess.check_output(["node",WABT,"-x","-j","Import",original]).decode()
    import_funcs=listing.count(" - func[")
    import_globals=listing.count(" - global[")
    result=bytearray(wasm[:8])
    if EXPORT in wasm:raise ValueError("Existing runtime observation export")
    marked=set()
    for kind,start,size in wasm_sections(wasm):
        data=wasm[start:start+size]
        if kind in (6,7,10):
            count,pos=take(data,0)
            if kind==6:
                gid=import_globals+count
                data=leb(count+1)+data[pos:]+b"\x7f\x01\x41\x00\x0b"
            elif kind==7:
                data=leb(count+1)+data[pos:]+leb(len(EXPORT))+EXPORT+b"\x03"+leb(gid)
            else:
                buf=bytearray(leb(count))
                for i in range(import_funcs,import_funcs+count):
                    n,pos=take(data,pos);body=data[pos:pos+n]
                    if i in (plan["initialize"],plan["caller"]):
                        if i==plan["caller"]:
                            at=plan["site"]-start-pos
                            if at<0 or not body.startswith(b"\x10"+leb(plan["callee"]),at):raise ValueError("Event instruction mismatch")
                            value=2
                        else:
                            locals_count,at=take(body,0)
                            for _ in range(locals_count):
                                _,at=take(body,at);at+=1
                            value=1
                        body=body[:at]+b"\x41"+leb(value)+b"\x24"+leb(gid)+body[at:]
                        marked.add(i)
                    buf.extend(leb(len(body)));buf.extend(body);pos+=n
                if pos!=len(data):raise ValueError("WASM body length mismatch")
                data=buf
        result.extend(section(kind,data))
    if len(marked)!=2:raise ValueError("Missing event site")
    return bytes(result),seed_info

