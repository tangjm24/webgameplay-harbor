"""Inventory native outcome hints in local Unity builds before requesting a source review."""
import json
import re
import struct
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2] / "build/y8-offline-screen"
OUTCOME = re.compile(r"(?:(?:Check|Is|On|Show|Handle|Trigger|Set|Do|Try|Open|Play)?(?:Win|Victory|Won|LevelComplete(?:d)?|AllClear|GameOver|LevelSuccess|LevelWon|FinishLevel)(?:UI|Panel|Screen|Popup|Condition|State)?|WinGame|WinLevel|CompleteLevel)", re.I)


def inspect(package):
    with package.open("rb") as stream:
        if stream.read(16) != b"UnityWebData1.0\x00":
            return {"status": "unsupported_container"}
        end, = struct.unpack("<I", stream.read(4))
        if not 20 <= end <= min(package.stat().st_size, 16_000_000):
            return {"status": "invalid_directory"}
        while stream.tell() < end:
            start, size, length = struct.unpack("<III", stream.read(12))
            if length > end - stream.tell():
                return {"status": "invalid_directory"}
            name = stream.read(length)
            if name.rsplit(b"/",1)[-1] != b"global-metadata.dat":
                continue
            stream.seek(start)
            header = stream.read(32)
            magic, version = struct.unpack_from("<II", header)
            if magic != 0xFAB11BAF:
                return {"status":"unsupported_metadata"}
            offset, count = struct.unpack_from("<II", header, 24)
            if offset + count > size:
                return {"status":"invalid_string_table"}
            stream.seek(start + offset)
            table = stream.read(count)
            hits = []
            for match in re.finditer(rb"(?:^|(?<=\x00))([A-Za-z_$][A-Za-z_$0-9]{2,90})(?=\x00)",table):
                symbol = match[1].decode("ascii")
                if OUTCOME.fullmatch(symbol):
                    hits.append({"symbol":symbol,"metadata_offset":offset+match.start(1)})
            return {"status":"metadata_read","version":version,"member":name.decode(),"hints":hits}
        return {"status":"metadata_absent"}


def main():
    results = []
    for line in (ROOT/"ledger.jsonl").read_text(encoding="utf8").splitlines():
        row=json.loads(line)
        if row["source_status"]!="source_insufficient" or "/unity_webgl/" not in row["entry"]:
            continue
        manifest=json.loads((ROOT/row["id"]/"manifest.json").read_text(encoding="utf8"))
        packages=[]
        for url, item in manifest.items():
            if re.search(r"\.data(?:\.(?:gz|br|unityweb))?$",urlsplit(url).path,re.I):
                packages.append(dict(url=url,sha256=item["sha256"],**inspect(ROOT/"assets"/item["path"])))
        results.append({"id":row["id"],"packages":packages})
    (ROOT/"unity-metadata-audit.json").write_text(json.dumps(results,indent=2),encoding="utf8")
    print(len(results),sum(any(p["status"]=="metadata_read" for p in r["packages"]) for r in results),sum(any(p.get("hints") for p in r["packages"]) for r in results))
    for r in results:
        if r['id'] in ('arrow_out','build_balance_webgl','ball_connect_puzzle'):
            print(r["id"],[x["symbol"] for p in r["packages"] for x in p.get("hints",[])][:30])


if __name__=="__main__":
    main()
