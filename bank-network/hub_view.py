"""What does the shared Hub record about a private bank-to-bank payment?

Reads every transaction and event on the local Hub in a block range (what any member's node can read) and searches all of it
for the payment's amount and the two wallets, each in two plain formats: the raw value (a 32-byte number, a 20-byte address) and text.
Control 1: the issued amount, which Rayls' docs say is public, must be found on the Hub by the same search.
Control 2: the same search on Bank B's own chain must find the payment's amount and the receiving wallet.
In the payment's own blocks the same search does find another known value, the sending wallet, so those blocks were really read.
"Not found" means not found in those two formats. It does not rule out other encodings.
The sending wallet in this demo is also the network's own admin account. Its hits are the routine block reports, which carry it
with or without a payment (control 3, a stretch with no payment), so this test cannot say whether the Hub shows a normal sender.
Usage: python hub_view.py run.json issue_from issue_to out.json   (run.json is written by payment_and_freeze.sh)
"""
import json, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path[:0] = [__file__.replace("\\", "/").rsplit("/", 2)[0] if "/" in __file__.replace("\\", "/") else ".."]
from keccak import keccak256

HUB, BANKS = "http://127.0.0.1:3445", {"A": "http://127.0.0.1:28545", "B": "http://127.0.0.1:28546"}
SENDER = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"  # public Anvil development account
AMOUNT, ISSUED = 4242171700000000000000, 90000500000000000000000  # 4,242.1717 and 90,000.5 with 18 decimals


def rpc(url, method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    d = json.load(urllib.request.urlopen(urllib.request.Request(url, data=body, headers={"content-type": "application/json"}), timeout=30))
    if "error" in d:
        raise RuntimeError(d["error"])
    return d["result"]


def forms(n):
    return {f"{n:064x}", str(n).encode().hex()}


def wallet_forms(a):
    """Raw bytes, then the address written as text, in lower case and in the usual mixed case."""
    low = a.lower()[2:]
    mixed = "".join(c.upper() if int(h, 16) > 7 else c for c, h in zip(low, keccak256(low.encode()).hex()))
    return {low, low.encode().hex(), mixed.encode().hex()}


def scan(url, lo, hi):
    def block(b):
        out = []
        for t in rpc(url, "eth_getBlockByNumber", [hex(b), True])["transactions"]:
            r = rpc(url, "eth_getTransactionReceipt", [t["hash"]])
            out.append((t["input"] + (t["from"] or "") + "".join("".join(l["topics"]) + l["data"] for l in r["logs"])).lower().replace("0x", ""))
        return out
    with ThreadPoolExecutor(8) as p:
        return [x for b in p.map(block, range(lo, hi + 1)) for x in b]


def search(blobs, recipient):
    want = {"payment_amount": forms(AMOUNT), "issued_amount": forms(ISSUED), "receiving_wallet": wallet_forms(recipient), "sending_wallet": wallet_forms(SENDER)}
    return {k: sum(any(f in b for f in v) for b in blobs) for k, v in want.items()}


def main():
    run, a, b, out = json.load(open(sys.argv[1])), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    pay = scan(HUB, *run["hub_blocks"])
    res = {"hub_blocks_with_the_payment": run["hub_blocks"], "hub_transactions": len(pay),
           "transactions_on_the_hub_containing": search(pay, run["recipient"]),
           "control_1_hub_blocks_when_the_token_was_issued": {"blocks": [a, b], **search(scan(HUB, a, b), run["recipient"])},
           "control_2_own_chain_of_bank_B": {"blocks": run["bank_b_blocks"], **search(scan(BANKS["B"], *run["bank_b_blocks"]), run["recipient"])},
           "control_3_hub_blocks_with_no_payment": {"blocks": [run["hub_blocks"][0] - 60, run["hub_blocks"][0] - 1], **search(scan(HUB, run["hub_blocks"][0] - 60, run["hub_blocks"][0] - 1), run["recipient"])}}
    json.dump(res, open(out, "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
