"""Who can stop a private payment? Tried on copies of the live contracts, nothing is sent.

eth_simulateV1 runs a list of calls on top of the newest block inside the server and throws the result away.
That lets this script act as the token's owner or as Circle's USDC blacklister without holding any key.
Each network is asked on two public servers. Every blocked call has the same call before the block as its control.
Usage: python who_can_stop.py mine
"""
import concurrent.futures, datetime, json, sys, time
import stranger_view as sv
from keccak import keccak256, sel

CUSDC, FUSDC = sv.NETS["ethereum_zama_cUSDC"]["token"], sv.NETS["arbitrum_fhenix_fUSDC"]["token"]
USDC = sv.CIRCLE_USDC[1]
ETH, ARB = sv.NETS["ethereum_zama_cUSDC"]["rpcs"], sv.NETS["arbitrum_fhenix_fUSDC"]["rpcs"]
SCAN = "https://api.routescan.io/v2/network/mainnet/evm/1/etherscan/api?module=logs&action=getLogs"
REASONS = {sel(s): s.split("(")[0] for s in ("OwnableUnauthorizedAccount(address)", "WrapperBlockedAddress(address)", "WrapperBlockedAccount(address)",
                                             "UnderlyingDenyListedAddress(address)", "EnforcedPause()")}
topic = lambda s: "0x" + keccak256(s.encode()).hex()
pad = lambda a: a.lower().replace("0x", "").rjust(64, "0")


def ask(url, to, sig, *args):
    return sv.rpc(url, "eth_call", [{"to": to, "data": sel(sig) + "".join(map(pad, args))}, "latest"])


def simulate(url, steps):
    """steps: (label, from, to, signature or ready-made call, args). Returns (label, 'went through' or the contract's own reason)."""
    calls = [{"from": f, "to": t, "data": s if s.startswith("0x") else sel(s) + "".join(map(pad, a))} for _, f, t, s, a in steps]
    got = sv.rpc(url, "eth_simulateV1", [{"blockStateCalls": [{"calls": calls}]}, "latest"])[0]["calls"]
    out = []
    for (label, *_), c in zip(steps, got):
        why = ((c.get("error") or {}).get("data") or c.get("returnData") or "0x")[:10]
        out.append([label, "went through" if c["status"] == "0x1" else "refused: " + REASONS.get(why, why)])
    return out


def zama(url):
    w = json.load(open("pinned_wallets.json"))["cUSDC"]
    s, r = w["sender"], w["receiver"]
    owner, lister = sv.addr(ask(url, CUSDC, "owner()")), sv.addr(ask(url, USDC, "blacklister()"))
    handle = ask(url, CUSDC, "confidentialBalanceOf(address)", s)
    pay = lambda label: (label, s, CUSDC, "confidentialTransfer(address,bytes32)", (r, handle))
    own = lambda label, sig, *a: (label, owner, CUSDC, sig, a)
    return {"server": url, "steps": simulate(url, [
        pay("private payment"), ("someone who is not the owner blocks the sender", r, CUSDC, "blockUser(address)", (s,)), pay("same payment after that attempt"),
        own("token owner blocks the sender", "blockUser(address)", s), pay("same payment"), own("owner unblocks", "unblockUser(address)", s), pay("same payment again"),
        ("Circle's USDC blacklister lists the sender on plain USDC", lister, USDC, "blacklist(address)", (s,)), pay("same payment, sender listed on USDC"),
        ("Circle removes the sender", lister, USDC, "unBlacklist(address)", (s,)),
        ("Circle lists the cUSDC contract itself", lister, USDC, "blacklist(address)", (CUSDC,)), pay("private payment inside the listed contract"),
        ("Circle removes the contract", lister, USDC, "unBlacklist(address)", (CUSDC,)),
        own("owner names itself pauser", "setPauser(address)", owner), own("pause", "pause()"), pay("same payment while paused")])}


def fhenix(url):
    """A real payment, run again. Only its payer could encrypt the amount, so the call comes from the transaction kept in data/. A withdrawal of 0.01 runs beside it."""
    tx, w = json.load(open("data/arbitrum_fhenix_fUSDC.json", encoding="utf-8"))["transaction"], json.load(open("pinned_wallets.json"))["fUSDC"]
    s, r, owner = w["sender"], w["receiver"], sv.addr(ask(url, FUSDC, "owner()"))
    assert [tx["from"].lower(), tx["to"].lower(), "0x" + tx["input"][34:74]] == [s.lower(), FUSDC.lower(), r.lower()], "the kept transaction is not the pinned payment"
    pay = lambda label: (label, s, FUSDC, tx["input"], ())
    out = lambda label: (label, s, FUSDC, "unshield(address,address,uint64)", (s, s, hex(10000)))
    own = lambda label, sig, *a: (label, owner, FUSDC, sig, a)
    return {"server": url, "payment": tx["hash"], "steps": simulate(url, [
        pay("private payment"), out("withdrawal"),
        ("someone who is not the owner blocks the payer", r, FUSDC, "blockAccount(address)", (s,)), pay("same payment after that attempt"), out("same withdrawal after that attempt"),
        own("token owner blocks the payer", "blockAccount(address)", s), pay("same payment"), out("same withdrawal"),
        own("owner unblocks the payer", "unblockAccount(address)", s), pay("same payment again"), out("same withdrawal again"),
        own("owner blocks the receiver", "blockAccount(address)", r), pay("same payment to the blocked receiver"), own("owner unblocks the receiver", "unblockAccount(address)", r),
        own("pause", "pause()"), pay("same payment while paused"), out("same withdrawal while paused")])}


def scan(address, topic0, lo=0, hi="latest", topic1=None):
    d = sv.fetch(f"{SCAN}&fromBlock={lo}&toBlock={hi}&page=1&offset=1000&address={address}&topic0={topic0}" + (f"&topic0_1_opr=and&topic1=0x{pad(topic1)}" if topic1 else ""))["result"]
    if not isinstance(d, list):
        raise RuntimeError(str(d)[:120])
    if len(d) == 1000:
        sv.note("TRUNCATED: explorer returned its maximum of 1000 rows")
    return d


def history():
    """Has any of it been used for real on cUSDC? Reads the contract's own events since it was created, and USDC's list."""
    used = {e: len(scan(CUSDC, topic(e))) for e in ("UserBlocked(address)", "Paused(address)", "ObserverAdded(address)")}
    when = lambda l: datetime.datetime.fromtimestamp(int(l["timeStamp"], 16), datetime.UTC).strftime("%Y-%m-%d %H:%M:%S")
    on, off = scan(USDC, topic("Blacklisted(address)"), topic1=CUSDC), scan(USDC, topic("UnBlacklisted(address)"), topic1=CUSDC)
    res = {"cUSDC_events_since_creation": used, "cUSDC_listed_by_circle": [[when(l), l["transactionHash"]] for l in on], "removed": [[when(l), l["transactionHash"]] for l in off]}
    a, b = int(on[0]["blockNumber"], 16), int(off[0]["blockNumber"], 16)
    for name, lo, hi in (("same_length_before", a - (b - a), a - 1), ("while_listed", a + 1, b - 1), ("same_length_after", b + 1, b + (b - a))):
        moves = scan(CUSDC, sv.ERC7984, lo, hi)
        res[name] = {"blocks": [lo, hi], "deposits": len(scan(CUSDC, topic("Wrap(address,uint256,bytes32)"), lo, hi)),
                     "cash_out_requests": sum(l["topics"][2] == sv.ZERO for l in moves), "cash_outs_paid": len(scan(CUSDC, topic("UnwrapFinalized(address,bytes32,bytes32,uint64)"), lo, hi)),
                     "private_payments": sum(sv.ZERO not in l["topics"][1:3] for l in moves)}
    return res


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "data"
    jobs = {"cUSDC on Ethereum": [(zama, u) for u in ETH], "fUSDC on Arbitrum": [(fhenix, u) for u in ARB]}
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        hist = pool.submit(history)
        res = {k: [pool.submit(f, u) for f, u in v] for k, v in jobs.items()}
        res = {k: [j.result() for j in v] for k, v in res.items()}
        res["history"] = hist.result()
    for k in jobs:
        a, b = res[k]
        res[k + ", both servers agree"] = a["steps"] == b["steps"]
        assert a["steps"][0][1] == "went through", "control failed: the untouched call must work"
    stamp = time.strftime("%Y-%m-%dT%H-%MZ", time.gmtime())
    json.dump({"run_utc": stamp, "cut_short": sv.NOTES, **res}, open(f"{out}/who-can-stop-{stamp}.json", "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
