"""Two private payments with a Noto token: what the shared ledger holds, and what each node can read.

Payment 1: bank A (node 1) pays bank B (node 2). Node 3 has no part in it.
Payment 2: bank B (node 2) pays bank C (node 3). Node 1 has no part in it except that it runs the notary.

python who_reads.py <abis folder> <output folder>
"""
import datetime, json, pathlib, sys, uuid
import noto as p

abis, out = sys.argv[1], pathlib.Path(sys.argv[2])
p.wait_ready()
run = uuid.uuid4().hex[:6]
notary, a, b, c = (f"{who}{run}@node{n}" for who, n in (("notary", 1), ("banka", 1), ("bankb", 2), ("bankc", 3)))
names = {p.address(x): x.split(run)[0] for x in (notary, a, b, c)}
addr = {v: k for k, v in names.items()}

# Amounts are long on purpose, so a short hex form can't turn up by chance.
MINT, PAY1, PAY2 = 9_000_017_300_000_000_771, 4_242_171_700_000_000_123, 1_313_717_900_000_000_457
MEMO = "0x" + f"memo-{uuid.uuid4().hex}".encode().hex()

first = p.height()
token = p.new_token(notary, notary, "TEST")
p.ok(notary, p.send(abis, token, notary, "mint", a, MINT))
tx1 = p.send(abis, token, a, "transfer", b, PAY1, MEMO)
r1 = p.ok(a, tx1)

SCHEMAS = {n: {s["signature"]: s["id"] for s in p.rpc(p.PALADIN[n], "pstate_listSchemas", "noto")} for n in p.PALADIN}


def coins(node):
    """Every coin of this token that this node can read, spent or not."""
    rows = []
    for sig, schema in SCHEMAS[node].items():
        if not sig.startswith("type=NotoCoin"):
            continue
        for s in p.rpc(p.PALADIN[node], "pstate_queryContractStates", "noto", token, schema, {"limit": 100}, "all"):
            rows.append({"owner": names.get(s["data"]["owner"].lower(), s["data"]["owner"]),
                         "amount": int(s["data"]["amount"], 0), "id": s["id"]})
    return sorted(rows, key=lambda x: x["amount"])


def view(node, tx):
    got = p.rpc(p.PALADIN[node], "ptx_getStateReceipt", tx) or {}
    return {"coins it can read, spent or not": coins(node),
            "record of this payment": {k: [s.get("data", s) for s in v] for k, v in got.items() if isinstance(v, list)}}


p.wait_synced(r1["blockNumber"])
after1 = {n: view(n, tx1) for n in p.PALADIN}

tx2 = p.send(abis, token, b, "transfer", c, PAY2)
r2 = p.ok(b, tx2)
p.wait_synced(r2["blockNumber"])
after2 = {n: view(n, tx2) for n in p.PALADIN}

control = p.open_control(abis, notary)
rows = p.ledger(first, p.height())

secret = {"payment 1 amount": PAY1, "payment 1 change": MINT - PAY1, "payment 2 amount": PAY2,
          "payment 2 change": PAY1 - PAY2, "issued amount": MINT, "bank A wallet": addr["banka"],
          "bank B wallet": addr["bankb"], "bank C wallet": addr["bankc"], "memo text": MEMO}
public = {**control, "notary wallet": addr["notary"],
          **{f"coin id {x['id'][:10]}": x["id"] for x in after2[1]["coins it can read, spent or not"]}}


def event(tx_hash):
    row = next(r for r in rows if r["hash"] == tx_hash)
    log = next(l for l in row["logs"] if l["address"].lower() == token)
    return {"block": row["block"], "signed by": names.get(row["from"].lower(), row["from"]), "to": row["to"], "log": log}


e1, e2 = event(r1["transactionHash"]), event(r2["transactionHash"])
b_coin = next(x["id"] for x in after2[1]["coins it can read, spent or not"] if x["owner"] == "bankb" and x["amount"] == PAY1)
result = {
    "run_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
    "token": token, "notary mode": "basic", "blocks searched": [first, rows[-1]["block"]], "transactions searched": len(rows),
    "should be hidden, found on the shared ledger": {k: p.search(rows, v) for k, v in secret.items()},
    "should be public, found on the shared ledger": {k: p.search(rows, v) for k, v in public.items()},
    "payment 1 on the shared ledger": e1, "payment 2 on the shared ledger": e2,
    "the coin made for bank B in payment 1 is named again when it is spent in payment 2":
        b_coin[2:].lower() in json.dumps(e1["log"]).lower() and b_coin[2:].lower() in json.dumps(e2["log"]).lower(),
    "after payment 1": after1, "after payment 2": after2,
    "amounts": {"issued": MINT, "payment 1": PAY1, "payment 2": PAY2}, "wallets": names, "memo": MEMO,
}
assert all(any(v.values()) for v in result["should be public, found on the shared ledger"].values()), "a control failed"
(out / "who-reads.json").write_text(json.dumps(result, indent=1), encoding="utf8")

for title in ("should be hidden, found on the shared ledger", "should be public, found on the shared ledger"):
    print(title)
    for k, v in result[title].items():
        print("  ", k, "FOUND" if any(v.values()) else "not found")
print("signed by", e1["signed by"], "|", e2["signed by"])
for when, seen in (("after payment 1", after1), ("after payment 2", after2)):
    print(when)
    for n, v in seen.items():
        print("   node", n, [(x["owner"], x["amount"]) for x in v["coins it can read, spent or not"]])
