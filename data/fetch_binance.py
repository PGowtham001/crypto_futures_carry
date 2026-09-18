"""
Download Binance USD-M perpetual history from the public archive (data.binance.vision).

What gets pulled, per symbol:
  futures/um/monthly/fundingRate/<SYM>          every funding print (8h, some 4h/1h)
  futures/um/monthly/klines/<SYM>/1d            perp daily bars, 00:00 UTC open
  spot/monthly/klines/<SPOT>/1d                 spot daily bars - the hedge leg

Delisted contracts stay in the archive, which is the main reason to use it instead of
the REST API: /fapi/v1/exchangeInfo only knows what trades today, and a universe built
from it has no LUNA, no FTT, no SRM - i.e. none of the names that blew up.

Resumable: a zip already on disk is skipped. ~20-30 min for the full USDT universe.
"""
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from xml.etree import ElementTree

import requests

S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
DL = "https://data.binance.vision/"
RAW = Path(__file__).parent / "raw"
NS = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
sess = requests.Session()


def s3_list(prefix, dirs=False):
    """All keys (or sub-prefixes) under prefix; the bucket pages at 1000."""
    out, marker = [], ""
    while True:
        r = sess.get(S3, params={"prefix": prefix, "delimiter": "/", "marker": marker}, timeout=60)
        r.raise_for_status()
        root = ElementTree.fromstring(r.content)
        if dirs:
            got = [p.text for p in root.findall("s:CommonPrefixes/s:Prefix", NS)]
        else:
            got = [k.text for k in root.findall("s:Contents/s:Key", NS)]
        out += got
        if root.findtext("s:IsTruncated", namespaces=NS) != "true":
            return out
        marker = root.findtext("s:NextMarker", namespaces=NS) or got[-1]


def spot_symbol(perp):
    # 1000PEPEUSDT on the perp side is PEPEUSDT on spot, priced 1000x lower.
    # The multiplier is stored alongside so the hedge ratio can be fixed later.
    m = re.match(r"^(1000000|1000)(.+)$", perp)
    if m and not perp.startswith("1000SATS"):
        return m.group(2), int(m.group(1))
    return perp, 1


def get(key):
    dst = RAW / key.replace("data/", "", 1)
    if dst.exists():
        return 0
    dst.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(5):
        try:
            r = sess.get(DL + key, timeout=60)
            if r.status_code == 200:
                dst.write_bytes(r.content)
                return 1
            if r.status_code == 404:
                return 0
        except requests.RequestException:
            pass
        time.sleep(1 + 2 * attempt)
    print("gave up on", key, file=sys.stderr)
    return 0


def keys_for(perp):
    spot, mult = spot_symbol(perp)
    ks = []
    ks += s3_list(f"data/futures/um/monthly/fundingRate/{perp}/")
    ks += s3_list(f"data/futures/um/monthly/klines/{perp}/1d/")
    ks += s3_list(f"data/spot/monthly/klines/{spot}/1d/")
    return [k for k in ks if k.endswith(".zip")], (perp, spot, mult)


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    perps = [p.rstrip("/").split("/")[-1] for p in s3_list("data/futures/um/monthly/fundingRate/", dirs=True)]
    perps = [p for p in perps if p.endswith("USDT")]          # USDT-margined only; USDC/BUSD books are thin
    print(len(perps), "USDT perps in the archive (live + delisted)")

    with ThreadPoolExecutor(16) as ex:
        listed = list(ex.map(keys_for, perps))
    keys = [k for ks, _ in listed for k in ks]
    with open(RAW / "symbol_map.csv", "w") as f:
        f.write("perp,spot,multiplier\n")
        for _, (p, s, m) in listed:
            f.write(f"{p},{s},{m}\n")
    print(len(keys), "files to check")

    with ThreadPoolExecutor(24) as ex:
        n = sum(ex.map(get, keys))
    print(n, "downloaded")
