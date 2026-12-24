"""Two private payments with a Zeto token (Zeto_AnonNullifier), which has no notary.

Bank A (node 2) pays bank B (node 3) twice. The issuer is on node 1 and has no part in either payment.
The second payment is sent with Paladin on the issuer's node switched off. Bank B then pays bank A once, to compare who signs.

python zeto_reads.py <abis folder> <output folder>
"""
import datetime, json, pathlib, sys, time, uuid
import noto as p

abis, out = sys.argv[1], pathlib.Path(sys.argv[2])
p.wait_ready()
run = uuid.uuid4().hex[:6]
issuer, a, b = (f"{who}{run}@node{n}" for who, n in (("issuer", 1), ("banka", 2), ("bankb", 3)))
MINT, PAY1, PAY2 = 9_000_017_300_000_000_771, 4_242_171_700_000_000_123, 1_313_717_900_000_000_457


def key(who):
    """A Zeto wallet is a public key of another kind, not an Ethereum address."""
    return p.rpc(p.node_of(who), "ptx_resolveVerifier", who, "domain:zeto:snark:babyjubjub",
                 "iden3_pubkey_babyjubjub_compressed_0x").lower()


addresses = {who.split(run)[0]: p.address(who) for who in (issuer, a, b)}
keys = {who.split(run)[0]: key(who) for who in (issuer, a, b)}
owners = {v.removeprefix("0x"): k for k, v in keys.items()}


def call(sender, to, function, rows, field):
    return p.rpc(p.node_of(sender), "ptx_sendTransaction", {
        "type": "private", "abi": p.load(abis, "IZetoFungible")["abi"], "function": function, "to": to, "from": sender,
        "data": {field: [{"to": who, "amount": str(n), "data": "0x"} for who, n in rows]}})


def coins(node):
    rows = []
    for s in p.rpc(p.PALADIN[node], "pstate_listSchemas", "zeto"):
        if "amount" not in s["signature"] or "owner" not in s["signature"]:
            continue
        for c in p.rpc(p.PALADIN[node], "pstate_queryContractStates", "zeto", token, s["id"], {"limit": 100}, "all"):
            owner = c["data"]["owner"].lower().removeprefix("0x")
            rows.append({"owner": owners.get(owner, owner), "amount": int(c["data"]["amount"], 0)})
    return sorted(rows, key=lambda x: x["amount"])


first = p.height()
token = p.ok(issuer, p.rpc(p.PALADIN[1], "ptx_sendTransaction", {
    "type": "private", "domain": "zeto", "abi": [{"type": "constructor", "inputs": [{"name": "tokenName", "type": "string"}]}],
    "function": "", "from": issuer, "data": {"tokenName": "Zeto_AnonNullifier"}}))["contractAddress"].lower()
p.ok(issuer, call(issuer, token, "mint", [(a, MINT)], "mints"))
for _ in range(60):
    if coins(2):
        break
    time.sleep(0.5)
assert coins(2), "bank A's node can't read the issued coin"
time.sleep(2)
start = time.time()
r1 = p.ok(a, call(a, token, "transfer", [(b, PAY1)], "transfers"))
took = round(time.time() - start, 1)
p.wait_synced(r1["blockNumber"])
seen = {f"node {n}": coins(n) for n in p.PALADIN}

try:
    p.node1_replicas(0)
    while p.node1_answers():
        time.sleep(1)
    r2 = p.receipt(a, call(a, token, "transfer", [(b, PAY2)], "transfers"), wait=30)
    issuer_off = not p.node1_answers()
    r3 = p.receipt(b, call(b, token, "transfer", [(a, 1_000)], "transfers"), wait=30)
finally:
    p.node1_replicas(1)

control = p.open_control(abis, f"control{run}@node2")  # not bank A, or its wallet would be on the ledger because of me
rows = p.ledger(first, p.height())
secret = {"payment 1 amount": PAY1, "payment 1 change": MINT - PAY1, "payment 2 amount": PAY2, "issued amount": MINT,
          **{f"{k} Ethereum address": v for k, v in addresses.items() if k != "issuer"},
          **{f"{k} Zeto key": v for k, v in keys.items() if k != "issuer"}}
signers = {}
for name, who, r in (("bank A, payment 1", a, r1), ("bank A, payment 2", a, r2), ("bank B, payment 3", b, r3)):
    account = next(x["from"] for x in rows if x["hash"] == r["transactionHash"])
    held = p.rpc(p.node_of(who), "keymgr_reverseKeyLookup", "ecdsa:secp256k1", "eth_address", account)
    signers[name] = {"account": account, "key name on the sender's own node": held["identifier"]}
# Who could stop this token: the functions of the contract behind it, its owner, and whether the owner can swap its code.
deployed = json.loads(p.kubectl("get", "smartcontractdeployment", "zeto-impl-anon-nullifier", "-o", "json"))
functions = sorted({x["name"] for x in json.loads(deployed["spec"]["abiJSON"]) if x["type"] == "function"})
owner = "0x" + p.rpc(p.BESU[1], "eth_call", {"to": token, "data": "0x8da5cb5b"}, "latest")[-40:]
code = p.rpc(p.BESU[1], "eth_getCode", token, "latest")
CLONE = "0x363d3d373d3d3d363d73"  # EIP-1167, a copy that always points at one fixed contract
assert code.startswith(CLONE)
behind = "0x" + code[len(CLONE):][:40]
assert behind == deployed["status"]["contractAddress"].lower(), "the function list is of another contract"
PROXY_SLOT = "0x360894a13ba1a3210667c828492db98dca3e2076cc3735a920a3ca505d382bbc"  # EIP-1967, set on a replaceable contract
replaceable = int(p.rpc(p.BESU[1], "eth_getStorageAt", behind, PROXY_SLOT, "latest"), 16) != 0
try:  # a simulation, nothing is sent: the owner calls upgradeToAndCall. 0xe07c8dba is UUPSUnauthorizedCallContext()
    p.rpc(p.BESU[1], "eth_call", {"from": owner, "to": token, "data": "0x4f1ef286" + behind[2:].rjust(64, "0")
                                  + f"{64:064x}" + f"{0:064x}"}, "latest")
    swap = "worked"
except p.RpcError as e:
    swap = f"refused: {e}"

result = {"run_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"), "token": token,
          "token type": "Zeto_AnonNullifier", "transactions searched": len(rows), "seconds for payment 1": took,
          "should be hidden, found on the shared ledger": {k: p.search(rows, v) for k, v in secret.items()},
          "should be public, found on the shared ledger": {k: p.search(rows, v) for k, v in {**control, "token": token}.items()},
          "coins each node could read after payment 1": seen,
          "payment 2 with the issuer's node off": {"went through": bool(r2 and r2.get("success")), "answer in time": bool(r2), "issuer still off": issuer_off},
          "contract": {"functions": functions, "owner": next((k for k, v in addresses.items() if v == owner), owner),
                       "token is a fixed copy (EIP-1167) of": behind, "that contract can be replaced (EIP-1967)": replaceable,
                       "simulation, the owner swaps the token's code": swap},
          "accounts that signed the payments": signers, "wallets": {"addresses": addresses, "keys": keys},
          "amounts": {"issued": MINT, "payment 1": PAY1, "payment 2": PAY2}}
assert all(any(v.values()) for v in result["should be public, found on the shared ledger"].values()), "a control failed"
assert issuer_off, "the issuer's node came back too early"
(out / "zeto-reads.json").write_text(json.dumps(result, indent=1), encoding="utf8")
for title in ("should be hidden, found on the shared ledger", "should be public, found on the shared ledger"):
    print(title)
    for k, v in result[title].items():
        print("  ", k, "FOUND" if any(v.values()) else "not found")
for k in ("coins each node could read after payment 1", "payment 2 with the issuer's node off",
          "contract", "accounts that signed the payments", "seconds for payment 1"):
    print(k, result[k])
