"""Who can read each live token today, and who decides? Read from the contracts, no key, nothing sent.
Usage: python readers_live.py data
"""
import concurrent.futures, json, re, sys, time
import stranger_view as sv
from keccak import sel
from full_history import BRIDGE
from who_can_stop import ask, topic

RAYLS, REGISTRY = "https://testnet-rpc.rayls.com", "0xA473291FFb33e2276F364fAE169f03c4406719e9"
SNOW, COTISCAN = "https://api.routescan.io/v2/network/mainnet/evm/43114/etherscan/api", "https://mainnet.cotiscan.io/api/v2"
T = {k: (n["rpcs"][0], n["token"] or sv.EUSDC) for k, n in sv.NETS.items()}
FHENIX_DAYS_WINDOWS = 400  # of 99,000 blocks each


def kind(url, a):
    if int(a, 16) == 0:
        return "not set"
    size = (len(sv.rpc(url, "eth_getCode", [a, "latest"])) - 2) // 2
    return f"{a} ({'contract' if size else 'plain account'})"


def addresses(url, to, sig):
    raw = ask(url, to, sig)[2:]
    return ["0x" + raw[128 + 64 * i + 24:192 + 64 * i] for i in range(int(raw[64:128], 16))]


def zama():
    u, t = T["ethereum_zama_cUSDC"]
    return {"owner": kind(u, sv.addr(ask(u, t, "owner()"))), "pauser": kind(u, sv.addr(ask(u, t, "pauser()"))), "observers_now": addresses(u, t, "observers()"),
            "follows_the_USDC_blacklist": ask(u, t, "getUnderlyingDenyListSelector()")[:10] == sel("isBlacklisted(address)")}


def fhenix():
    u, t = T["arbitrum_fhenix_fUSDC"]
    head = int(sv.rpc(u, "eth_blockNumber", []), 16)
    names = {topic(s): s.split("(")[0] for s in ("ObserverGranted(bytes32,address,uint64,uint8,address[],bytes32[])", "ObserverRevoked(bytes32,address)", "ObserverSet(address)",
                                                 "AccountBlocked(address)", "AccountUnblocked(address)", "Paused(address)", "Unpaused(address)", "Upgraded(address)")}
    with concurrent.futures.ThreadPoolExecutor(8) as p:
        got = list(p.map(lambda i: sv.rpc(u, "eth_getLogs", [{"address": t, "topics": [list(names)], "fromBlock": hex(head - (i + 1) * 99000 + 1), "toBlock": hex(head - i * 99000)}]), range(FHENIX_DAYS_WINDOWS)))
    logs = sorted((l for g in got for l in g), key=lambda l: (int(l["blockNumber"], 16), int(l["logIndex"], 16)))
    when = lambda b: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(int(sv.rpc(u, "eth_getBlockByNumber", [b, False])["timestamp"], 16)))
    times = {b: when(b) for b in {l["blockNumber"] for l in logs}}
    events = [[times[l["blockNumber"]], names[l["topics"][0]], l["transactionHash"]] for l in logs]
    open_grants = {l["topics"][1] for l in logs if names[l["topics"][0]] == "ObserverGranted"} - {l["topics"][1] for l in logs if names[l["topics"][0]] == "ObserverRevoked"}
    first = sv.rpc(u, "eth_getBlockByNumber", [hex(head - FHENIX_DAYS_WINDOWS * 99000 + 1), False])["timestamp"]
    return {"owner": kind(u, sv.addr(ask(u, t, "owner()"))), "pauser": kind(u, sv.addr(ask(u, t, "pauser()"))),
            "events_since": time.strftime("%Y-%m-%d", time.gmtime(int(first, 16))), "grants_not_revoked": len(open_grants), "events": events}


def published(explorer, address):
    """A contract's published interface. For a proxy, the interface of the code behind it."""
    c = sv.fetch(f"{explorer}/smart-contracts/{address}")
    return published(explorer, c["implementations"][0]["address_hash"]) if c.get("implementations") else c["abi"]


def control(abi):
    """The number of functions, and the names that point to an extra reader or to a way of stopping a payment."""
    names = [f["name"] for f in abi if f["type"] == "function"]
    assert names, "nothing published, so an empty list would mean nothing"
    return {"functions": len(names), "could_read_or_stop": sorted(n for n in names if re.search("audit|observ|view|pause|freez|block|black|deny|sanction|suspend", n, re.I))}


def eerc():
    u, t = T["avalanche_eERC"]
    changes = sv.fetch(f"{SNOW}?module=logs&action=getLogs&fromBlock=0&toBlock=latest&page=1&offset=100&address={t}&topic0={topic('AuditorChanged(address,address)')}")["result"]
    abi = json.loads(sv.fetch(f"{SNOW}?module=contract&action=getsourcecode&address={t}")["result"][0]["ABI"])
    return {"owner": kind(u, sv.addr(ask(u, t, "owner()"))), "auditor": kind(u, sv.addr(ask(u, t, "auditor()"))),
            "auditor_set_on": [time.strftime("%Y-%m-%d", time.gmtime(int(l["timeStamp"], 16))) for l in changes], "token": control(abi)}


def coti():
    u, t = T["coti_pUSDCe"]
    return {"plain_amount_transfers_allowed": bool(int(ask(u, t, "publicAmountsEnabled()"), 16)), "token": control(published(COTISCAN, t)), "bridge": control(published(COTISCAN, BRIDGE))}


def rayls():
    listed = addresses(RAYLS, REGISTRY, "getAuditorAccounts()")  # also holds accounts that still wait for a copy of the reading key
    auditors = sum(int(ask(RAYLS, REGISTRY, "isAuditor(address)", a), 16) for a in listed)
    return {"status": "testnet pilot", "accounts_with_the_reading_key": auditors, "on_the_auditor_list_without_it": len(listed) - auditors,
            "registry_owner": kind(RAYLS, sv.addr(ask(RAYLS, REGISTRY, "owner()"))),
            "pools": {name: control(published(sv.RAYLS_API, a)) for name, a in sv.RAYLS_VAULTS.items()}}


def main():
    jobs = {"cUSDC": zama, "fUSDC": fhenix, "eUSDC": eerc, "p.USDC.e": coti, "Enygma Public": rayls}
    with concurrent.futures.ThreadPoolExecutor(5) as p:
        futs = {k: p.submit(f) for k, f in jobs.items()}
        res = {k: f.result() for k, f in futs.items()}
    stamp = time.strftime("%Y-%m-%dT%H-%MZ", time.gmtime())
    json.dump({"run_utc": stamp, **res}, open(f"{sys.argv[1] if len(sys.argv) > 1 else 'data'}/readers-{stamp}.json", "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
