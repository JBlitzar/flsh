"""Download the manufacturer drawings used by the commercial-reflector comparison.

PDFs are deliberately not committed; they land in the gitignored datasheets/ folder.
Run `uv run reflector fetch-datasheets` to download missing files and verify the
rest, or add --check to verify only.
"""
import argparse
import hashlib
import sys
import urllib.error
import urllib.request
from pathlib import Path

SHEETS = {
    "br075.pdf": (
        "http://www.lumotrix.com/wp-content/uploads/2014/08/BR075-15-30-38-C1C-BV18-Datasheet.pdf",
        "7c164ea9fa0833f5371a5fe006f272d8a93dd38928bde048c8e2d8eafe40085f",
    ),
    "br062.pdf": (
        "http://www.lumotrix.com/wp-content/uploads/2014/09/BR062-15-30-60-C1C-BV18-Datasheet.pdf",
        "31899182a78abaabb397efaa836feff7b976264ed1a3f8bcfd998ddb3d531cf5",
    ),
    "hg085.pdf": (
        "http://www.lumotrix.com/wp-content/uploads/2015/11/HG08515-25-38-C1C-Datasheet-2015-10193.pdf",
        "a98ac0da0ba9f4c35f415e6c0a87a3996b260b50d51886166a9fa67629f391aa",
    ),
    "kclp1858crvr.pdf": (
        "https://www.khatod.com/downloads/documents/kclp1858crvr_technical_datail.pdf",
        "0b52a3d3e8a15812d4b596946c458efde86866d4dca375fde23cf056510774e3",
    ),
    "kclp1858mevr.pdf": (
        "https://www.khatod.com/downloads/documents/kclp1858mevr_technical_datail.pdf",
        "d5e2a59898d35b3070cefb8994a47aeed7094b48678f7fabff2eb3e212692006",
    ),
    "kclp1859crvr.pdf": (
        "https://www.khatod.com/downloads/documents/kclp1859crvr_technical_datail.pdf",
        "0b1132e822167a02f1e5dec4352e076d4c8a89b8e8cf502253fbcc1320a9b901",
    ),
    "kclp1859cr.pdf": (
        "https://www.khatod.com/downloads/documents/kclp1859cr_technical_datail.pdf",
        "7a4f5d0cc16a356898f6749c5a7caf3a2561aaacac87f4a57908fd29f0e41c7d",
    ),
    "barbara.pdf": (
        "https://www.ledil.com/data/prod/Barbara/13700/13700-ds.pdf",
        "5cf068e3d6ad855426ca165e3435d7e8bc6e3916c3283d561e438f0e8662de72",
    ),
    "alise70.pdf": (
        "https://www.ledil.com/data/prod/Alise/16903/16903-ds.pdf",
        "f10e078945312a3dc94e400c93968d7d4792f14275b93a3cf3f963be45cc039a",
    ),
    "adelia110.pdf": (
        "https://www.ledil.com/data/prod/Adelia/18319/18319-ds.pdf",
        "f2b5fda02866cfb34fbfa90e4132ee495b9b360d4d4ef43ba935034bd08bcf2c",
    ),
    "adelia70.pdf": (
        "https://www.ledil.com/data/prod/Adelia/16423/16423-ds.pdf",
        "4130ba3024fb10180e81ff83e8d5da8b3b51191366664ff2685d8a745a054f90",
    ),
    "alise110.pdf": (
        "https://www.ledil.com/data/prod/Alise/16899/16899-ds.pdf",
        "1158e4b7e610c676584a447e756b21c1046e2818836188a683514bd96e6a7aab",
    ),
    "lena.pdf": (
        "https://www.ledil.com/data/prod/Lena/11979/11979-ds.pdf",
        "1f5bc65bc0bb8dd9a345c99e4a12a19c8220fba05940f84fc6bfe4445906e79b",
    ),
    "kclp1858cr.pdf": (
        "https://www.khatod.com/downloads/documents/kclp1858cr_technical_datail.pdf",
        "b601f221572a30e2efa433311a7e8dffcef3a7269f5f8910de015676f4087d4e",
    ),
    "mirella_mechanical.pdf": (
        "https://www.ledil.com/data/prod/Mirella/15558/"
        "F15558_MIRELLA-G2-S_001_MechanicalDrawing_002.pdf",
        "60f525d105035fcf56dcb1f38f28fc93c8833355fc9f7ac7393abb7654a12c63",
    ),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(url, path):
    request = urllib.request.Request(url, headers={"User-Agent": "reflector-sim/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        path.write_bytes(response.read())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify existing files without downloading")
    parser.add_argument("--force", action="store_true", help="re-download even when the hash matches")
    parser.add_argument("--dest", type=Path, default=Path(__file__).resolve().parents[2] / "datasheets")
    args = parser.parse_args()

    args.dest.mkdir(parents=True, exist_ok=True)
    failed = False
    for name, (url, expected) in SHEETS.items():
        path = args.dest / name
        if path.exists() and not args.force:
            if digest(path) == expected:
                print(f"ok      {name}")
                continue
            print(f"stale   {name}")
            if args.check:
                failed = True
                continue
        if args.check:
            print(f"missing {name}")
            failed = True
            continue
        try:
            download(url, path)
        except (urllib.error.URLError, TimeoutError) as error:
            print(f"failed  {name}: {error}")
            failed = True
            continue
        if digest(path) != expected:
            print(f"changed {name}: hash mismatch, upstream file may have been updated")
            failed = True
        else:
            print(f"fetched {name}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
