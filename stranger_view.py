"""What can a stranger read in one private payment?

Read-only. For each network this finds a recent private transfer between two
ordinary accounts (no contract code at either address, sender calls the token
itself), reads the transaction and receipt from two servers, compares them, and
saves the raw JSON plus the fields a stranger can see.

The script picks direct wallet-to-wallet sends on purpose; other transactions can expose more or less.

Usage: python stranger_view.py mine            (newest payments)
       python stranger_view.py mine --replay   (the exact payments in the article)
Use a folder of your own such as mine/. The folder data/ holds the saved results, and a new run would replace the raw files there.
"""
import concurrent.futures
import json, os, sys, time, urllib.request

UA = {"content-type": "application/json", "user-agent": "Mozilla/5.0"}
ZERO = "0x" + "0" * 64
EUSDC = "0x38865385e5c037c8c11b039861899139cfcafba4"  # eERC token seen on Avalanche mainnet
INDICATOR_SEL = "a415f269"  # balanceOfIsIndicator()
# What a stranger gets back when asking the token contract for someone else's balance
# Circle's published native USDC addresses, https://developers.circle.com/stablecoins/usdc-contract-addresses (read 22 Dec 2026)
CIRCLE_USDC = {1: "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48", 42161: "0xaf88d065e77c8cc2239327c5edb3a432268e5831",
               43114: "0xb97ef9ef8734c71904d8002f8b6bc66dd9c48a6e"}
BALANCE_CALLS = {"confidentialBalanceOf(address)": "0x344ff101", "balanceOf(address)": "0x70a08231"}
ERC7984 = "0x67500e8d0ed826d2194f514dd0d8124f35648ab6e3fb5e6ed867134cffe661e9"  # ConfidentialTransfer(address,address,bytes32)
EERC = "0x1fe42c57a12ee7d4848276c111f82c24fe213a94a603b21da88785cd882c9ccf"     # PrivateTransfer(address,address,uint256[7],address)
COTI = "0x51d0ad1c942bf69951ef3f74b4b135c487a07fcefe7c0247e1940b708654c5a3"     # Transfer(address,address,(uint256,uint256),(uint256,uint256))

NETS = {
    "ethereum_zama_cUSDC": dict(chain=1, status="mainnet", topic=ERC7984, token="0xe978f22157048e5db8e5d07971376e86671672b2",
        rpcs=["https://ethereum-rpc.publicnode.com", "https://rpc.mevblocker.io"], span=5000, tries=5),
    "arbitrum_fhenix_fUSDC": dict(chain=42161, status="mainnet", topic=ERC7984, token="0xaaf2bf3beb6a3660acd3d3710c64ba255455275b",
        rpcs=["https://arb1.arbitrum.io/rpc", "https://arbitrum.drpc.org"], span=30000, tries=60),
    "coti_pUSDCe": dict(chain=2632500, status="mainnet", topic=COTI, token="0x63C9a1D05471fc8d47C83968725Dcfdcb5410392",
        rpcs=["https://mainnet.coti.io/rpc"], logs="https://mainnet.cotiscan.io/api/v2/addresses/0x63C9a1D05471fc8d47C83968725Dcfdcb5410392/logs",
        second="https://mainnet.cotiscan.io/api/v2/transactions/"),
    "avalanche_eERC": dict(chain=43114, status="mainnet", topic=EERC, token=None,
        rpcs=["https://api.avax.network/ext/bc/C/rpc", "https://avalanche.drpc.org"],
        scan="https://api.routescan.io/v2/network/mainnet/evm/43114/etherscan/api?module=logs&action=getLogs&fromBlock=0&toBlock=latest&page=1&offset=1000&address=" + EUSDC + "&topic0=" + EERC),
}


NOTES = []


def note(text):
    """A list was cut short. Print it and keep it, so the saved file says so too."""
    print(text)
    NOTES.append(text)


def fetch(url, body=None, attempts=4):
    err = None
    for i in range(attempts):
        try:
            data = json.dumps(body).encode() if body else None
            return json.load(urllib.request.urlopen(urllib.request.Request(url, data=data, headers=UA), timeout=40))
        except Exception as e:  # public servers rate-limit; wait and retry
            err = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"{url.split('?')[0]}: {err}")


def rpc(url, method, params):
    d = fetch(url, {"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    if "error" in d:
        raise RuntimeError(f"{url}: {d['error']}")
    return d["result"]


def addr(topic):
    return "0x" + topic[-40:]


def candidates(n):
    if "logs" in n:
        for i in fetch(n["logs"])["items"]:
            tp = [t for t in i["topics"] if t]
            if tp[0] == n["topic"]:
                yield tp, i["transaction_hash"], n["token"], i["data"]
    elif "scan" in n:
        rows = fetch(n["scan"])["result"]
        for i in sorted(rows, key=lambda r: -int(r["timeStamp"], 16)):
            yield i["topics"], i["transactionHash"], i["address"], i["data"]
    else:
        head = int(rpc(n["rpcs"][0], "eth_blockNumber", []), 16)
        for k in range(n["tries"]):
            hi = head - k * n["span"]
            for i in reversed(rpc(n["rpcs"][0], "eth_getLogs", [{"fromBlock": hex(hi - n["span"] + 1), "toBlock": hex(hi),
                                                                "address": n["token"], "topics": [n["topic"]]}])):
                yield i["topics"], i["transactionHash"], i["address"], i["data"]
            time.sleep(0.2)


def pick(n):
    """First payment where the sender itself calls the token and both ends are plain accounts."""
    url = n["rpcs"][0]
    for topics, tx, token, data in candidates(n):
        if len(topics) < 3 or ZERO in topics[1:3]:
            continue
        s, r = addr(topics[1]), addr(topics[2])
        t = rpc(url, "eth_getTransactionByHash", [tx])
        if not t or t["from"].lower() != s.lower() or (t["to"] or "").lower() != token.lower() or s.lower() == r.lower():
            continue
        if any(rpc(url, "eth_getCode", [a, "latest"]) not in ("0x", "0x0") for a in (s, r)):
            continue
        return topics, tx, token, data, t
    return None


def symbol(url, token):
    try:
        raw = bytes.fromhex(rpc(url, "eth_call", [{"to": token, "data": "0x95d89b41"}, "latest"])[2:])
        return raw[64:].split(b"\0")[0].decode()
    except Exception:
        return None


def ask_balance(url, token, who):
    """Unsigned read call, exactly what anyone can send. Returns the raw answer for each method the token has."""
    got = {}
    for method, sel in BALANCE_CALLS.items():
        try:
            got[method] = rpc(url, "eth_call", [{"to": token, "data": sel + who[2:].lower().rjust(64, "0")}, "latest"])
        except Exception as e:
            got[method] = "call failed: " + str(e).split("}")[0][-90:]
    if token.lower() == EUSDC:  # eERC keeps balances per underlying token id
        try:
            got["balanceOf(address,uint256) id 1"] = rpc(url, "eth_call", [{"to": token, "data": "0x00fdd58e" + who[2:].lower().rjust(64, "0") + "1".rjust(64, "0")}, "latest"])
        except Exception as e:
            got["balanceOf(address,uint256) id 1"] = "call failed: " + str(e)[-90:]
    return got


def fhenix_indicator(url, token, topic):
    """balanceOf on Fhenix tokens is an indicator. Read it for recent holders next to the encrypted handle."""
    head = int(rpc(url, "eth_blockNumber", []), 16)
    seen = []
    for k in range(20):
        hi = head - k * 30000
        for l in reversed(rpc(url, "eth_getLogs", [{"fromBlock": hex(hi - 29999), "toBlock": hex(hi), "address": token, "topics": [topic]}])):
            for a in (addr(l["topics"][1]), addr(l["topics"][2])):
                if int(a, 16) and a not in seen:
                    seen.append(a)
        if len(seen) >= 12:
            break
    is_ind = int(rpc(url, "eth_call", [{"to": token, "data": "0x" + INDICATOR_SEL}, "latest"]), 16)
    rows = [{"holder": a, "balanceOf": int(rpc(url, "eth_call", [{"to": token, "data": "0x70a08231" + a[2:].rjust(64, "0")}, "latest"]), 16) / 1e6} for a in seen[:12]]
    return {"balanceOfIsIndicator": bool(is_ind), "holders_read": len(rows), "rows": rows}


def run_sapphire(out):
    """Oasis Sapphire: the newest contract call whose data is encrypted. A stranger cannot tell what it does."""
    pinned = PINNED.get("oasis_sapphire")
    d = fetch("https://nexus.oasis.io/v1/sapphire/transactions" + (f"/{pinned[2:]}" if pinned else "?limit=100"))["transactions"]
    enc = [x for x in d if x.get("encryption_envelope") and x.get("success")]
    if not enc:
        return {"network": "oasis_sapphire", "result": "no encrypted call in the newest 100 transactions"}
    x = enc[0]
    tx = "0x" + x["eth_hash"]
    url = "https://sapphire.oasis.io"
    assert int(rpc(url, "eth_chainId", []), 16) == 23294
    t = rpc(url, "eth_getTransactionByHash", [tx])
    json.dump({"explorer": x, "primary": url, "transaction": t}, open(f"{out}/oasis_sapphire.json", "w"), indent=1)
    return {"network": "oasis_sapphire", "status": "mainnet", "chain_id": 23294, "tx": tx, "time_utc": x["timestamp"], "encrypted_calls_in_newest_100": None if pinned else len(enc),
            "visible_caller": t["from"], "visible_contract": t["to"], "visible_native_value": int(t["value"], 16), "call_data_start": t["input"][:42],
            "call_data_format": x["encryption_envelope"].get("format"), "second_source_agrees": t["from"].lower() == (x.get("sender_0_eth") or "").lower()}


def backing(url, token, chain):
    """underlying() on ERC-7984 wrappers, tokenAddresses(1) on the eERC converter."""
    call = "0x6f307dc3" if token.lower() != EUSDC else "0xe5df8b84" + "1".rjust(64, "0")
    try:
        a = addr(rpc(url, "eth_call", [{"to": token, "data": call}, "latest"]))
    except Exception:
        return {"underlying": None, "is_circle_usdc": None}
    return {"underlying": a, "is_circle_usdc": a.lower() == CIRCLE_USDC.get(chain)}


def observers(url, token):
    """Zama wrapper only: accounts allowed to decrypt every balance and transfer."""
    try:
        raw = rpc(url, "eth_call", [{"to": token, "data": "0xb3f54d82"}, "latest"])[2:]
        return ["0x" + raw[128 + 64 * i + 24:128 + 64 * (i + 1)] for i in range(int(raw[64:128], 16))]
    except Exception:
        return None


def load_pinned(n, tx):
    """Replay mode: the same payment as the published run."""
    url = n["rpcs"][0]
    t, rc = rpc(url, "eth_getTransactionByHash", [tx]), rpc(url, "eth_getTransactionReceipt", [tx])
    log = next(l for l in rc["logs"] if l["topics"][0] == n["topic"])
    return log["topics"], tx, log["address"], log["data"], t


def same_logs(rpc_logs, explorer_logs):
    """Every event equal on the node and on the explorer: contract, topics and data."""
    a = sorted((int(l["logIndex"], 16), l["address"].lower(), [t.lower() for t in l["topics"]], l["data"].lower()) for l in rpc_logs)
    b = sorted((l["index"], l["address"]["hash"].lower(), [t.lower() for t in l["topics"] if t], l["data"].lower()) for l in explorer_logs)
    return a == b


def run_net(name, n, out):
    url = n["rpcs"][0]
    got = int(rpc(url, "eth_chainId", []), 16)
    assert got == n["chain"], f"wrong chain {got}"
    p = load_pinned(n, PINNED[name]) if PINNED.get(name) else pick(n)
    if not p:
        return {"network": name, "result": "no clean account-to-account payment found in the range searched"}
    topics, tx, token, data, t = p
    receipt = rpc(url, "eth_getTransactionReceipt", [tx])
    block = rpc(url, "eth_getBlockByNumber", [t["blockNumber"], False])
    raw = {"primary": url, "transaction": t, "receipt": receipt}
    same, second = None, None
    if len(n["rpcs"]) > 1:
        second = n["rpcs"][1]
        try:
            r2 = rpc(second, "eth_getTransactionReceipt", [tx])
            raw["second_receipt"] = r2
            same = [(l["address"].lower(), l["topics"], l["data"]) for l in r2["logs"]] == [(l["address"].lower(), l["topics"], l["data"]) for l in receipt["logs"]]
        except Exception as e:
            same = f"second server failed: {str(e)[:80]}"
    elif "second" in n:
        second = n["second"] + tx
        e = fetch(second)
        raw["second_explorer"] = e
        el = fetch(second + "/logs")["items"]
        raw["second_explorer_logs"] = el
        same = e["hash"].lower() == tx.lower() and e["from"]["hash"].lower() == t["from"].lower() and e["to"]["hash"].lower() == token.lower() and same_logs(receipt["logs"], el)
    json.dump(raw, open(f"{out}/{name}.json", "w"), indent=1)
    return {"network": name, "status": n["status"], "chain_id": n["chain"], "tx": tx, "block": int(t["blockNumber"], 16),
            "time_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(int(block["timestamp"], 16))),
            "tx_succeeded": receipt["status"] == "0x1",
            "visible_token": [token, symbol(url, token)], "backing": backing(url, token, n["chain"]), "observers_on_chain": observers(url, token), "visible_sender": addr(topics[1]), "visible_receiver": addr(topics[2]),
            "amount_field_raw": (topics[3] if n["topic"] == ERC7984 else data), "sender_balance_as_seen_by_stranger": ask_balance(url, token, addr(topics[1])),
            "auditor_address_in_event": addr(topics[3]) if n["topic"] == EERC else None, "fee_payer": t["from"], "method_selector": t["input"][:10], "second_source": second, "second_source_agrees": same}


RAYLS_API = "https://testnet-explorer.rayls.com/api/v2"
RAYLS_VAULTS = {"usdr_vault": "0x1Edb224cf8637F92efaDAF47Ef9e70C044D75584", "rls_vault": "0x97b5d78DBe06D8c8c843f87b5Aa2d8587b890795",
                "shared_vault": "0x9C5Ad5e5Ea5b5910E7fD1E1CC7b70ce0e4bF06c2"}
NOT_A_PAYMENT = {"PartialWithdrawal", "PaidOut", "CoinLocked", "CoinUnlocked"}


def event_name(log):
    return ((log.get("decoded") or {}).get("method_call") or log["topics"][0]).split("(")[0]


def rayls_payments():
    """Newest first: transactions that spend a note and create encrypted notes, with no public withdrawal."""
    seen = {}
    for v in RAYLS_VAULTS.values():
        nxt = ""
        for _ in range(4):
            d = fetch(f"{RAYLS_API}/addresses/{v}/logs{nxt}")
            for i in d["items"]:
                seen.setdefault(i["transaction_hash"], (i["block_number"], set()))[1].add(event_name(i))
            if not d.get("next_page_params"):
                break
            nxt = "?" + "&".join(f"{k}={x}" for k, x in d["next_page_params"].items())
        else:
            note(f"TRUNCATED: older events of vault {v} were not read")
    return [tx for tx, (_, ev) in sorted(seen.items(), key=lambda kv: -kv[1][0])
            if {"EncryptedNote", "Nullifier"} <= ev and not NOT_A_PAYMENT & ev]


def run_rayls(out):
    """Enygma Public testnet pilot."""
    url, pinned = "https://testnet-rpc.rayls.com", PINNED.get("rayls_enygma_public")
    assert int(rpc(url, "eth_chainId", []), 16) == 7295799
    for tx in [pinned] if pinned else rayls_payments():
        rc = rpc(url, "eth_getTransactionReceipt", [tx])
        if rc is None and not pinned:
            continue  # want both sources for the sample
        t = rpc(url, "eth_getTransactionByHash", [tx])
        e, lg = fetch(f"{RAYLS_API}/transactions/{tx}"), fetch(f"{RAYLS_API}/transactions/{tx}/logs")["items"]
        json.dump({"primary": url, "transaction": t, "receipt": rc, "explorer_tx": e, "explorer_logs": lg}, open(f"{out}/rayls_enygma_public.json", "w"), indent=1)
        params = lambda i: (i.get("decoded") or {}).get("parameters", [])
        touched = {i["address"]["hash"].lower() for i in lg}
        return {"network": "rayls_enygma_public", "status": "testnet pilot", "chain_id": 7295799, "tx": tx, "block": int(t["blockNumber"], 16),
                "time_utc": e["timestamp"], "tx_succeeded": e["status"] == "ok", "vaults_touched": sorted(k for k, v in RAYLS_VAULTS.items() if v.lower() in touched),
                "submitter": t["from"], "called_contract": t["to"],
                "events": [{"event": event_name(i), "contract": i["address"]["hash"],
                            "address_params": {p["name"]: p["value"] for p in params(i) if p["type"] == "address"},
                            "amount_params": {p["name"]: p["value"] for p in params(i) if "amount" in p["name"].lower() or (event_name(i) == "Transfer" and p["name"] == "value")}} for i in lg],
                "second_source": "explorer run by Rayls, like the node, so this is one operator, not two",
                "second_source_agrees": e["from"]["hash"].lower() == t["from"].lower() and same_logs(rc["logs"], lg) if rc else "node returned no receipt"}
    return {"network": "rayls_enygma_public", "result": "no shielded payment found in the pages searched"}


PINNED = {}


def main():
    out = next((a for a in sys.argv[1:] if not a.startswith("--")), "mine")
    os.makedirs(out, exist_ok=True)
    if "--replay" in sys.argv:  # re-read exactly the payments in the article
        PINNED.update(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pinned.json"))))
        assert set(PINNED) == {*NETS, "oasis_sapphire", "rayls_enygma_public"}, "pinned.json must name one payment per network"
    stamp = time.strftime("%Y-%m-%dT%H-%MZ", time.gmtime())
    fx = NETS["arbitrum_fhenix_fUSDC"]
    jobs = [("fhenix_indicator_balances", lambda: {"network": "fhenix_indicator_balances", **fhenix_indicator(fx["rpcs"][0], fx["token"], fx["topic"])}), ("oasis_sapphire", lambda: run_sapphire(out))] + [(name, lambda name=name, n=n: run_net(name, n, out)) for name, n in NETS.items()] + [("rayls_enygma_public", lambda: run_rayls(out))]

    def safe(job):
        try:
            return job[1]()
        except Exception as e:
            return {"network": job[0], "error": f"{type(e).__name__}: {str(e)[:200]}"}

    with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
        res = list(pool.map(safe, jobs))
    print(json.dumps(res, indent=1))
    json.dump({"run_utc": stamp, "cut_short": NOTES, "results": res}, open(f"{out}/summary-{stamp}.json", "w"), indent=1)


if __name__ == "__main__":
    main()
