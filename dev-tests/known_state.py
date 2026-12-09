"""Private oracle: one real +90 degree layer turn followed by its native inverse."""
import gzip
import hashlib
import json


async def install(page, root):
    path = root / "Build/RubiksWGL_build.asm.code.unityweb"
    original = path.read_bytes()
    if hashlib.sha256(original).hexdigest() != "4f1ea3761b9371d7e4fddefd7be41f57ae452f7d623c761c5375e58b490610d1":
        raise ValueError("Unknown game build")
    code = gzip.decompress(original).decode()
    start = code.index("function cdf(")
    end = code.index("function ", start + 9)
    shuffle = code[start:end]
    select = "i=Vdh(0,0,3,0)|0;switch"
    rotate = "Tah(g,Rcf(g,h,0,i?1:-1,0)|0,0)|0;"
    if shuffle.count(select) != 1 or shuffle.count(rotate) != 1:
        raise ValueError("Unknown shuffle coroutine")
    shuffle = shuffle.replace(select, "c[(c[f>>2]|0)+32>>2]=1;i=0;switch")
    shuffle = shuffle.replace(rotate, """
        (function(owner){
           globalThis.fixtureReady=()=>!a[owner+52];
           globalThis.fixtureInverse=()=>Tah(owner,Rcf(owner,0,0,-1,0)|0,0);
        })(g);
        Tah(g,Rcf(g,0,0,1,0)|0,0);
    """)
    # Ordinary JS mode allows the private fixture closure; all native win code is unchanged.
    modified = (code[:start] + shuffle + code[end:]).replace('"use asm";', "", 1)
    # The legacy loader detects compression by the Unity-specific gzip comment.
    header_end = original.index(b"UnityWeb Compressed Content (gzip)\0") + len(b"UnityWeb Compressed Content (gzip)\0")
    body = original[:header_end] + gzip.compress(modified.encode(), compresslevel=1)[10:]
    await page.route("**/" + path.name, lambda route: route.fulfill(body=body, content_type="application/octet-stream"))


async def exercise(page, native, log):
    # Unity can initialize controller statics before its first interactive menu frame.
    for _ in range(12):
        if (await page.evaluate(native))["phase"] != 0:
            break
        await page.mouse.click(850, 700)
        await page.wait_for_timeout(500)
    await page.wait_for_function(
        f"() => window.fixtureReady?.() && ({native})()?.phase === 1 && ({native})()?.solved === 0",
        timeout=45000)
    before = await page.evaluate(native)
    await page.evaluate("window.fixtureInverse()")
    await page.wait_for_function(f"() => ({native})()?.phase === 2", timeout=20000)
    after = await page.evaluate(native)
    if after["solved"] != 1:
        raise AssertionError(after)
    (log / "fixture.json").write_text(json.dumps({"after_turn": before, "after_inverse": after}, indent=2))
