"""Small JSON-RPC helper for a local three-node Paladin 1.0.0 network. Local test keys only.

ABIS is the folder made by unpacking abis.tar.gz from the Paladin 1.0.0 release.
"""
import json, pathlib, subprocess, time, urllib.request, uuid

PALADIN = {n: f"http://127.0.0.1:31{n + 4}48" for n in (1, 2, 3)}
BESU = {n: f"http://127.0.0.1:31{n + 4}45" for n in (1, 2, 3)}


class RpcError(Exception):
    pass


def rpc(url, method, *params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params)}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        out = json.loads(e.read())
    if out.get("error"):
        raise RpcError(" ".join(str(out["error"][k]) for k in ("message", "data") if out["error"].get(k)))
    return out.get("result")


def node_of(who):
    return PALADIN[int(who[-1])]


def address(who):
    return rpc(node_of(who), "ptx_resolveVerifier", who, "ecdsa:secp256k1", "eth_address").lower()


def receipt(who, tx_id, wait=60, full=False):
    """Wait for the result of a transaction. None means there was no result in time."""
    end = time.time() + wait
    while time.time() < end:
        got = rpc(node_of(who), "ptx_getTransactionReceipt" + ("Full" if full else ""), tx_id)
        if got:
            return got
        time.sleep(0.5)
    return None


def ok(who, tx_id, **kw):
    got = receipt(who, tx_id, **kw)
    assert got and got.get("success"), f"transaction did not go through: {got}"
    return got


def wait_ready(wait=300):
    """Paladin restarts each node once during setup. Wait until all three know the token types and reach each other."""
    end = time.time() + wait
    while True:
        try:
            for url in PALADIN.values():
                assert {"noto", "pente"} <= set(rpc(url, "domain_listDomains"))
                for n in PALADIN:
                    rpc(url, "ptx_resolveVerifier", f"ready@node{n}", "ecdsa:secp256k1", "eth_address")
            return
        except (OSError, RpcError, AssertionError, ValueError):
            if time.time() > end:
                raise
            time.sleep(3)


def load(abis, name):
    return json.loads((pathlib.Path(abis) / f"{name}.json").read_text(encoding="utf8"))


def constructor(hooks):
    if hooks:
        options = [{"name": "hooks", "type": "tuple", "components": [
            {"name": "privateGroup", "type": "tuple", "components": [
                {"name": "salt", "type": "bytes32"}, {"name": "members", "type": "string[]"}]},
            {"name": "publicAddress", "type": "address"}, {"name": "privateAddress", "type": "address"}]}]
    else:
        options = [{"name": "basic", "type": "tuple", "components": [
            {"name": n, "type": "bool"} for n in ("restrictMint", "allowBurn", "allowLock")]}]
    return {"type": "constructor", "inputs": [
        *({"name": n, "type": "string"} for n in ("name", "symbol", "notary", "notaryMode")),
        {"name": "options", "type": "tuple", "components": options}]}


def new_token(creator, notary, name, hooks=None):
    options = {"hooks": hooks} if hooks else {"basic": {"restrictMint": True, "allowBurn": True, "allowLock": True}}
    tx = rpc(node_of(creator), "ptx_sendTransaction", {
        "type": "private", "domain": "noto", "abi": [constructor(bool(hooks))], "function": "", "from": creator,
        "data": {"name": name, "symbol": name, "notary": notary, "notaryMode": "hooks" if hooks else "basic",
                 "options": options}})
    return ok(creator, tx)["contractAddress"].lower()


def send(abis, token, sender, function, to, amount, memo="0x"):
    return rpc(node_of(sender), "ptx_sendTransaction", {
        "type": "private", "abi": load(abis, "INotoPrivate")["abi"], "function": function, "to": token,
        "from": sender, "data": {"to": to, "amount": str(amount), "data": memo}})


def balance(abis, token, asker, account):
    got = rpc(node_of(asker), "ptx_call", {
        "type": "private", "domain": "noto", "abi": load(abis, "INotoPrivate")["abi"], "function": "balanceOf",
        "to": token, "from": asker, "data": {"account": account}})
    return int(got["totalBalance"])


def height():
    return int(rpc(BESU[1], "eth_blockNumber"), 16)


def ledger(first, last):
    """Everything the shared ledger holds in these blocks, as one lowercase text per transaction."""
    rows = []
    for n in range(first, last + 1):
        for tx in rpc(BESU[3], "eth_getBlockByNumber", hex(n), True)["transactions"]:
            rcpt = rpc(BESU[3], "eth_getTransactionReceipt", tx["hash"])
            rows.append({"block": n, "hash": tx["hash"], "from": tx["from"], "to": tx["to"], "status": rcpt["status"],
                         "logs": rcpt["logs"], "text": json.dumps([tx, rcpt]).lower()})
    return rows


def forms(value):
    """The plain formats searched for. A number: 32-byte hex, short hex, decimal digits as text. An address or text: hex."""
    if isinstance(value, int):
        return {"hex, 32 bytes": f"{value:064x}", "hex, short": f"{value:x}", "digits as text": str(value).encode().hex()}
    return {"hex": value.lower().removeprefix("0x")}


def search(rows, value):
    return {form: [r["hash"] for r in rows if needle in r["text"]] for form, needle in forms(value).items()}


def wait_synced(block):
    """Wait until all three Paladin nodes have read the shared ledger up to this block, so an empty answer means no record."""
    end = time.time() + 30
    for url in PALADIN.values():
        while int(str(rpc(url, "bidx_getConfirmedBlockHeight")), 0) < block:
            assert time.time() < end, "a node was behind"
            time.sleep(0.5)
    time.sleep(3)


def open_control(abis, sender):
    """Put a known amount and address on the shared ledger in the open, in a public contract. The search has to find both."""
    amount, account, pub = 7_777_123_400_000_000_999, "0x" + uuid.uuid4().hex + "aabbccdd", load(abis, "BondTrackerPublic")
    ok(sender, rpc(node_of(sender), "ptx_sendTransaction", {
        "type": "public", "abi": pub["abi"], "bytecode": pub["bytecode"], "function": "", "from": sender,
        "data": {"owner": account, "issueDate_": 1, "maturityDate_": 2, "currencyToken_": account, "faceValue_": amount}}))
    return {"control amount": amount, "control address": account}


def kubectl(*args):
    return subprocess.run(["docker", "exec", "paladin-test", "kubectl", "-n", "paladin", *args],
                          check=True, capture_output=True, text=True).stdout


def node1_replicas(count):
    """0 switches Paladin on node 1 off, 1 switches it back on. The Besu node beside it keeps running."""
    kubectl("scale", "statefulset/paladin-node1", f"--replicas={count}")


def node1_answers():
    try:
        rpc(PALADIN[1], "domain_listDomains")
        return True
    except (OSError, ValueError):
        return False
