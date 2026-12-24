"""Which COTI payments were sent with the amount in the open? Read only, nothing is sent.

COTI's private USDC takes an encrypted amount or a plain one. For every private transfer that full_history.py counted, this script looks at the function
the token was called with. When another contract paid, the explorer's trace holds that call.
It says how the amount was handed to the token. It does not show that an encrypted amount can't be worked out some other way.
Usage: python coti_amounts.py mine          (run full_history.py first)
"""
import collections, concurrent.futures, json, pathlib, sys, time
import full_history as fh
import stranger_view as sv
from keccak import sel

TOKEN, TRACE = sv.NETS["coti_pUSDCe"]["token"], "https://mainnet.cotiscan.io/api/v2/transactions/{}/raw-trace"
PLAIN = {sel(s): (s, i) for s, i in (("transfer(address,uint256)", 1), ("transferFrom(address,address,uint256)", 2), ("transferAndCall(address,uint256,bytes)", 1))}  # i is the place of the amount
LOCKED = {sel(s): s for s in ("transfer(address,((uint256,uint256),bytes))", "transferFrom(address,address,((uint256,uint256),bytes))", "transferAndCall(address,((uint256,uint256),bytes),bytes)",
                              "transferGT(address,uint256)", "transferFromGT(address,address,uint256)")}  # GT is a value the calling contract already holds encrypted


def calls(node):
    """Every call inside a trace that did not fail."""
    for c in node if isinstance(node, list) else [node]:
        if not c.get("error"):
            yield c
            yield from calls(c.get("calls") or [])


def token_calls(tx):
    return [c["input"] for c in calls(sv.fetch(TRACE.format(tx))) if (c.get("to") or "").lower() == TOKEN.lower() and c["input"][:10] in {**PLAIN, **LOCKED}]


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "data")
    counted = json.load(open(max(out.glob("full-history-2*.json"))))["results"]["p.USDC.e"]
    end = counted["last_block"]
    left = {l[2] for l in fh.records("COTI", fh.BRIDGE, [[fh.COTI_IN, fh.COTI_OUT]], 0, end) if l[3][0] == fh.COTI_OUT}
    private = [l[2] for l in fh.records("COTI", TOKEN, [[sv.COTI]], 0, end)
               if fh.who(l[3][1]) and fh.who(l[3][2]) and not (fh.who(l[3][2]) == fh.BRIDGE and l[2] in left)]
    assert len(private) == counted["private_transfers_with_both_addresses_readable"], "not the transfers full_history.py counted"
    txs, block = sorted(set(private)), {l[2]: l[0] for l in fh.records("COTI", TOKEN, [[sv.COTI]], 0, end)}
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        made = dict(zip(txs, pool.map(token_calls, txs)))
    assert {t: len(c) for t, c in made.items()} == collections.Counter(private), "a transfer without its call, or a call without its transfer"
    plain = []
    for t in txs:
        for c in made[t]:
            if c[:10] in PLAIN:
                name, i = PLAIN[c[:10]]
                seen = {x["hash"]: x["input"] for x in fh.rpc("COTI", "eth_getBlockByNumber", [hex(block[t]), True])["transactions"]}  # the node shows only the payer's own call, so a call made by another contract rests on the explorer alone
                plain.append({"transaction": t, "function": name, "amount": int(c[10 + 64 * i:74 + 64 * i], 16) / 1e6, "called_by_the_payer_and_the_node_agrees": seen[t] == c})
    res = {"last_block": end, "private_transfers": len(private), "function_the_token_was_called_with": collections.Counter(LOCKED.get(c[:10]) or PLAIN[c[:10]][0] for t in txs for c in made[t]),
           "amount_in_the_open": plain}
    stamp = time.strftime("%Y-%m-%dT%H-%MZ", time.gmtime())
    json.dump({"run_utc": stamp, "cut_short": sv.NOTES, **res}, open(out / f"coti-amounts-{stamp}.json", "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
