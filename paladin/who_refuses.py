"""Can the party in charge of a Noto token refuse a private payment, and allow it again?

Uses Paladin's own bond sample (BondTracker and InvestorList, release 1.0.0) as the token's rule. The custodian keeps
the list of approved receivers. Bank A (node 3) pays bank B (node 1), and the custodian (node 2) is neither of them.

python who_refuses.py <abis folder> <output folder>
"""
import datetime, json, pathlib, re, sys, time, uuid
import noto as p

abis, out = sys.argv[1], pathlib.Path(sys.argv[2])
p.wait_ready()
run = uuid.uuid4().hex[:6]
issuer, custodian, bank_a, bank_b = (
    f"{who}{run}@node{n}" for who, n in (("issuer", 1), ("custodian", 2), ("banka", 3), ("bankb", 1)))
ISSUED, FUND, PAY = 1_000_000, 50_000, 1_234
contract = {n: p.load(abis, n) for n in ("BondTracker", "BondTrackerPublic", "InvestorList")}


def method(name, fn):
    return next(x for x in contract[name]["abi"] if x.get("name") == fn)


group = p.rpc(p.PALADIN[1], "pgroup_createGroup", {
    "domain": "pente", "name": f"bond-{run}", "members": [issuer, custodian],
    "configuration": {"evmVersion": "shanghai", "externalCallsEnabled": "true"}})
group_address = p.ok(issuer, group["genesisTransaction"])["contractAddress"]


def private(who, to, fn, args):
    """A transaction inside the issuer and custodian's private group."""
    return p.rpc(p.node_of(who), "pgroup_sendTransaction", {
        "domain": "pente", "group": group["id"], "from": who, "to": to, "input": args, "function": fn})


public_tracker = p.ok(issuer, p.rpc(p.PALADIN[1], "ptx_sendTransaction", {
    "type": "public", "abi": contract["BondTrackerPublic"]["abi"], "bytecode": contract["BondTrackerPublic"]["bytecode"],
    "function": "", "from": issuer, "data": {"owner": group_address, "issueDate_": int(time.time()),
    "maturityDate_": int(time.time()) + 86400, "currencyToken_": group_address, "faceValue_": 1}}))["contractAddress"]

tx = p.rpc(p.PALADIN[1], "pgroup_sendTransaction", {
    "domain": "pente", "group": group["id"], "from": issuer, "bytecode": contract["BondTracker"]["bytecode"],
    "function": next(x for x in contract["BondTracker"]["abi"] if x["type"] == "constructor"),
    "input": {"name": "BOND", "symbol": "BOND", "custodian": p.address(custodian), "publicTracker": public_tracker}})
p.ok(issuer, tx)
tracker = p.receipt(issuer, tx, full=True)["domainReceipt"]["receipt"]["contractAddress"]
approved = p.rpc(p.PALADIN[1], "pgroup_call", {
    "domain": "pente", "group": group["id"], "from": issuer, "to": tracker, "input": [],
    "function": method("BondTracker", "investorList")})
approved = next(iter(approved.values()))

token = p.new_token(issuer, custodian, "BOND", hooks={
    "privateGroup": {"salt": group["id"], "members": group["members"]},
    "publicAddress": group_address, "privateAddress": tracker})
p.ok(issuer, p.send(abis, token, issuer, "mint", custodian, ISSUED))


def balances():
    return {who.split(run)[0]: p.balance(abis, token, who, who) for who in (custodian, bank_a, bank_b)}


def reason(message):
    """The contract's own words, which arrive as hex inside the error message."""
    text = re.search(r"08c379a0" + "[0-9a-f]{64}" + "([0-9a-f]{64})([0-9a-f]+)", message or "")
    return bytes.fromhex(text[2])[:int(text[1], 16)].decode() if text else message


def pay(step, sender, to, amount=PAY):
    before, start = balances(), p.height()
    tx = p.send(abis, token, sender, "transfer", to, amount)
    got = p.receipt(sender, tx, wait=45)
    time.sleep(2)
    records = [l for r in p.ledger(start + 1, p.height()) for l in r["logs"] if l["address"].lower() == token]
    row = {"step": step, "from": sender.split(run)[0], "to": to.split(run)[0], "amount": amount,
           "went through": bool(got and got.get("success")), "reason given": reason((got or {}).get("failureMessage")),
           "answer in time": bool(got), "balances before": before, "balances after": balances(),
           "new token records on the shared ledger": len(records)}
    print(json.dumps(row))
    return row


def change_list(fn, who):
    p.ok(custodian, private(custodian, approved, method("InvestorList", fn), {"addr": p.address(who)}))
    print(fn, who.split(run)[0])


change_list("addInvestor", bank_a)
steps = [pay("setup, the custodian funds bank A", custodian, bank_a, FUND)]
steps.append(pay("bank B was never approved", bank_a, bank_b))
change_list("addInvestor", bank_b)
steps.append(pay("the custodian approves bank B", bank_a, bank_b))
change_list("removeInvestor", bank_b)
steps.append(pay("the custodian takes bank B off the list", bank_a, bank_b))
steps.append(pay("bank B, still off the list, pays bank A, which is on it", bank_b, bank_a, 34))
change_list("addInvestor", bank_b)
steps.append(pay("the custodian approves bank B again", bank_a, bank_b))


def try_edit(who):
    """Someone other than the custodian tries to change the list."""
    try:
        got = p.receipt(who, private(who, approved, method("InvestorList", "removeInvestor"), {"addr": p.address(bank_a)}), wait=20)
        if not got:
            return "no answer in 20 seconds"
        return "worked" if got.get("success") else f"refused: {got.get('failureMessage')}"[:300]
    except p.RpcError as e:
        return f"refused: {e}"[:300]


edits = {"bank A": try_edit(bank_a), "issuer": try_edit(issuer)}
steps.append(pay("after those attempts, bank B pays bank A", bank_b, bank_a, 35))
result = {"run_utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"), "token": token,
          "notary mode": "hooks", "rule": "BondTracker and InvestorList from Paladin 1.0.0", "steps": steps,
          "others try to take bank A off the list": edits}
print("others edit the list:", edits)
assert all(s["answer in time"] for s in steps)
assert [s["went through"] for s in steps] == [True, False, True, False, True, True, True]
assert all(v.startswith("refused") for v in edits.values())
for s in steps:
    if not s["went through"]:
        assert s["balances before"] == s["balances after"] and s["new token records on the shared ledger"] == 0
        assert s["reason given"].startswith("Investor is not registered")
(out / "who-refuses.json").write_text(json.dumps(result, indent=1), encoding="utf8")
