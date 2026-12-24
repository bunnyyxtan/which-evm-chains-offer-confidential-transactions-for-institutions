"""Does a private Noto payment move while the notary's Paladin node is switched off?

Bank B (node 2) pays bank C (node 3) twice. The notary is on node 1. The second payment is sent with
Paladin on node 1 off. The Besu node beside it keeps running, so the shared ledger itself is not affected.

python notary_off.py <abis folder> <output folder>
"""
import datetime, json, pathlib, sys, time, uuid
import noto as p

abis, out = sys.argv[1], pathlib.Path(sys.argv[2])
WAIT = 30
p.wait_ready()
run = uuid.uuid4().hex[:6]
notary, b, c = (f"{who}{run}@node{n}" for who, n in (("notary", 1), ("bankb", 2), ("bankc", 3)))
token = p.new_token(notary, notary, "TEST")
p.ok(notary, p.send(abis, token, notary, "mint", b, 1_000_000))
for _ in range(40):
    if p.balance(abis, token, b, b):
        break
    time.sleep(0.5)

start = time.time()
p.ok(b, p.send(abis, token, b, "transfer", c, 1_111))
normal = round(time.time() - start, 1)
print("notary on, payment took", normal, "seconds")

try:
    p.node1_replicas(0)
    while p.node1_answers():
        time.sleep(1)
    before = p.height()
    tx = p.send(abis, token, b, "transfer", c, 2_222)
    while_off = p.receipt(b, tx, wait=WAIT)
    still_off = not p.node1_answers()
    records = [l for r in p.ledger(before + 1, p.height()) for l in r["logs"] if l["address"].lower() == token]
    try:
        lookup = f"bank C has {p.balance(abis, token, c, c)}"
    except p.RpcError as e:
        lookup = f"failed: {e}".strip()
finally:
    p.node1_replicas(1)
print("notary off, result after", WAIT, "seconds:", while_off, "| node 1 still off:", still_off,
      "| new token records on the ledger:", len(records), "| balance lookup", lookup)
back = time.time()
later = p.receipt(b, tx, wait=40)
result = {"run_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"), "token": token,
          "seconds with the notary on": normal, "seconds waited with the notary off": WAIT,
          "result with the notary off": while_off, "notary still off at the end of the wait": still_off,
          "new token records on the shared ledger with the notary off": len(records),
          "bank C's balance lookup with the notary off": lookup,
          "result after switching the notary back on": later and {k: later.get(k) for k in ("success", "failureMessage", "blockNumber")},
          "seconds until that result": later and round(time.time() - back, 1)}
assert while_off is None and still_off and not records
assert later and later.get("success"), "the payment did not settle after the notary came back"
(out / "notary-off.json").write_text(json.dumps(result, indent=1), encoding="utf8")
print("after switching it back on:", result["result after switching the notary back on"], result["seconds until that result"])
