"""Does the public fUSDC balance move by 0.0001 whatever is paid?

Both wallets of the pinned payment (see stranger_view.py) are read one block before it and at its block, on two servers.

Run: python stand_in.py mine
"""
import glob, json, sys, time

import stranger_view as sv

ARCHIVES = ("https://arbitrum-one.public.blastapi.io", "https://arb-pokt.nodies.app")


def balance(server, token, wallet, block):
    call = {"to": token, "data": "0x70a08231" + wallet[2:].lower().rjust(64, "0")}
    return int(sv.rpc(server, "eth_call", [call, hex(block)]), 16) / 1e6


def main(out):
    rows = json.load(open(sorted(glob.glob(f"{out}/summary-*.json"))[-1]))["results"]
    pin = next(r for r in rows if r.get("network") == "arbitrum_fhenix_fUSDC")
    token = sv.NETS["arbitrum_fhenix_fUSDC"]["token"]
    read = lambda server, side: [balance(server, token, pin[side], pin["block"] + d) for d in (-1, 0)]
    seen = [{"server": s, "payer": read(s, "visible_sender"), "receiver": read(s, "visible_receiver")} for s in ARCHIVES]
    stamp = time.strftime("%Y-%m-%dT%H-%MZ", time.gmtime())
    result = {"run_utc": stamp, "payment": pin["tx"], "public_balance_before_and_after": seen}
    json.dump(result, open(f"{out}/stand-in-{stamp}.json", "w"), indent=1)
    print(json.dumps(result, indent=1))
    for s in seen:
        steps = [round(after - before, 4) for before, after in (s["payer"], s["receiver"])]
        assert steps == [-0.0001, 0.0001], s


if __name__ == "__main__":
    main(sys.argv[1])
