"""If a token gets a new reader tomorrow, can that reader open old payments too?

Tried on copies of the live contracts. Nothing is sent and no amount is decrypted. eth_simulateV1 runs a list of calls on top of the
newest block inside the server and throws the result away, so the script can act as a token's owner without holding any key.
- cUSDC and fUSDC: the network's own access contract is asked whether the new reader may open two old payments, before and after the
  change. One is from the day of the token's first private payment, the other is the payment in the article. On fUSDC the reader also
  tries to stretch what it was given, to more payments and to a later end date.
- eUSDC: a real payment runs again on the block before it happened, once with the auditor's key as it was and once with another key there.
- Enygma Public (testnet): an auditor is added to the live registry, then everyone who might replace the reading key tries to.
Each mainnet token is asked on a public server, and on your own as well if ETHEREUM_RPC, ARBITRUM_RPC and AVALANCHE_RPC are set (I used
Alchemy). Only the name of a server is saved or shown, because the full address can hold a key.
Usage: python new_reader.py data
"""
import concurrent.futures, json, os, re, sys, time
import stranger_view as sv
from keccak import sel
from readers_live import RAYLS, REGISTRY, T, addresses
from who_can_stop import CUSDC, FUSDC, ask, pad, topic

NEW, OTHER = "0x" + "1" * 40, "0x" + "2" * 40  # made-up accounts
# The hidden amounts of two payments with each token, as their transactions show them. First an old one, then the one in the article.
OLD = {CUSDC: ("0x0fd651280f90c690b2d77f43156d84299335b2dd20ff00000000000000010500",  # 30 December 2025, 0x6c7ee2a99104c19a5e3ccc41543af5ce85b55c65e141e24832585cc462b8bf36
               "0xc7e2cff76fb1b7f1122b8a3f2d145d7b790628328aff00000000000000010500"),  # 22 December 2026, 0x6e24a509c1525dfc16c8a598e12d35e200d75cf21533f7da88c58f69d165ec79
       FUSDC: ("0x9407c435e23ba9241558859c77a30c462adc92bdccf013390925eff1c1240500",  # 21 October 2026, 0x2b87ebced886d769e74681486a4cbdd2e6560050f678356b158fa43054a80e4f
               "0xcf3f89f019053e4c8d5061fe64e74ad94e3fb37883e5235498c56ed7c89a0500")}  # 22 December 2026, 0x7a65c090c6387d21f2ac1f60d37ee1119cb695691886a1b89dfc03b3df44a33a
ZAMA_ACCESS = "0xcA2E8f1F656CD25C01F05d0b243Ab1ecd4a8ffb6"  # from ZamaConfig.sol in cUSDC's published code
FHENIX_BOOK = "0xC0F4e00E531a2B086492Ae3DCC1515038307196b"  # from FHE.sol in fUSDC's published code. It leads to the access contract
PERMIT = "(address,uint64,address,uint256,address,uint8,address[],bytes32[],bytes32,bytes,bytes)"
SAYS_YES = "0x631626ba7e60e01b60005260206000f3"  # code that accepts any signature. It stands in for the new reader signing for itself
REGISTRY_CREATED = "0x472504db63c0a47fd71cdb3a1f22caf4510a61ce49d713e42bdadfea70d3f4a9"
REASONS = {sel(s): s.split("(")[0] for s in ("OwnableUnauthorizedAccount(address)", "PermissionInvalid_IssuerSignature()", "PermissionInvalid_Expired()", "InvalidProof()",
                                             "NotAuditor(address)", "AuditorPublicKeyAlreadySet()", "ImportNotOpen()")}
MONTH = 30 * 86400
NOT_ITS_OWN = "0x" + "3" * 64  # a made-up amount, which no token holds
name_of = lambda url: url.split("/")[2]


def enc(args):
    """Contract arguments as hex. A list is an array, a tuple a group of fields with an array in it, bytes are bytes, the rest is one word each."""
    head = tail = ""
    for a in args:
        if isinstance(a, (list, tuple, bytes)):
            head += pad(hex(32 * len(args) + len(tail) // 2))
            tail += enc(a) if isinstance(a, tuple) else pad(hex(len(a))) + (enc(a) if isinstance(a, list) else a.hex().ljust(-(-len(a) // 32) * 64, "0"))
        else:
            head += pad(a if isinstance(a, str) else hex(a))
    return head + tail


def answer(label, worked, data):
    """A label that is a question gets the contract's yes or no. Any other label gets 'went through' or the contract's reason for refusing."""
    question, reason = label.endswith("?"), REASONS.get((data or "0x")[:10], (data or "0x")[:10])
    if worked:
        return [label, ("yes" if int(data, 16) else "no") if question else "went through"]
    return [label, ("no, " if question else "refused: ") + reason]


def run(url, *blocks, overrides=None, last_block_at=None):
    """Each block is a list of (label, from, to, function, arguments) and builds on everything before it."""
    body = [{"calls": [{"from": f, "to": t, "data": sel(s) + enc(a)} for _, f, t, s, a in b]} for b in blocks]
    body[0]["stateOverrides"] = overrides or {}
    if last_block_at:
        body[-1]["blockOverrides"] = {"time": hex(last_block_at)}
    got = sv.rpc(url, "eth_simulateV1", [{"blockStateCalls": body}, "latest"])
    return [answer(step[0], c["status"] == "0x1", (c.get("error") or {}).get("data") or c.get("returnData")) for b, g in zip(blocks, got) for step, c in zip(b, g["calls"])]


def zama(url):
    (first, later), owner = OLD[CUSDC], sv.addr(ask(url, CUSDC, "owner()"))
    open_it = lambda label, who, amount: (label, who, ZAMA_ACCESS, "isHandleDelegatedForUserDecryption(address,address,address,bytes32)", (CUSDC, who, CUSDC, amount))
    may = lambda when: [open_it(f"{when}, may the new reader open the payment of 30 December 2025?", NEW, first), open_it(f"{when}, may the new reader open the payment of 22 December 2026?", NEW, later)]
    return {"server": name_of(url), "steps": run(url, [
        *may("before"), ("someone who is not the owner adds a reader", OTHER, CUSDC, "addObserver(address)", (NEW,)), *may("after that attempt"),
        ("the owner adds a reader", owner, CUSDC, "addObserver(address)", (NEW,)), *may("with the reader added"),
        open_it("may the new reader open a made-up amount?", NEW, NOT_ITS_OWN), open_it("may anyone else open the payment of 30 December 2025?", OTHER, first)],
        [("the owner removes the reader", owner, CUSDC, "removeObserver(address)", (NEW,)), *may("with the reader removed")])}


def fhenix(url):
    (first, later), sender = OLD[FUSDC], json.load(open("pinned_wallets.json"))["fUSDC"]["sender"]
    owner, access = sv.addr(ask(url, FUSDC, "owner()")), sv.addr(ask(url, sv.addr(ask(url, FHENIX_BOOK, "getTm(uint256)", "1")), "acl()"))
    until = int(sv.rpc(url, "eth_getBlockByNumber", ["latest", False])["timestamp"], 16) + MONTH
    everything, one_account, one_payment = (0, [], []), (1, [sender], []), (2, [], [later])
    open_it = lambda label, who, scope, amount, ends=until: (label, who, access, f"isAllowedWithPermission({PERMIT},uint256)", ((FUSDC, ends, who, 0, "0x0", *scope, "0x1", b"\1", b"\1"), amount))
    may = lambda when, scope: [open_it(f"{when}, may the new reader open the payment of 21 October 2026?", NEW, scope, first), open_it(f"{when}, may the new reader open the payment of 22 December 2026?", NEW, scope, later)]
    grant = lambda label, by, scope: (label, by, FUSDC, "grantObserver((address,uint64,uint8,address[],bytes32[]))", ((NEW, until, *scope),))
    _, by, to, function, args = grant("", owner, everything)
    number = sv.rpc(url, "eth_call", [{"from": by, "to": to, "data": sel(function) + enc(args)}, "latest"])  # the token's own number for the grant, needed to revoke it
    return {"server": name_of(url), "steps": run(url, [
        *may("before", everything), grant("someone who is not the owner grants everything", OTHER, everything), *may("after that attempt", everything),
        grant("the owner grants the payment of 22 December 2026 only", owner, one_payment), *may("with that grant", one_payment),
        open_it("may the new reader stretch that grant to everything?", NEW, everything, first),
        grant("the owner grants one account only, the sender of that payment", owner, one_account), *may("with that grant", one_account),
        grant("the owner grants everything for 30 days", owner, everything), *may("with that grant", everything),
        open_it("may the new reader open a made-up amount?", NEW, everything, NOT_ITS_OWN), open_it("may anyone else open the payment of 21 October 2026?", OTHER, everything, first),
        open_it("may the new reader give that grant a later end date?", NEW, everything, first, until + MONTH)],
        [("the owner revokes that grant", owner, FUSDC, "revokeObserver(bytes32)", (number,)), *may("after that", everything), *may("under the grant for one payment", one_payment)],
        [*may("after the 30 days, under the grant for one payment", one_payment),
         open_it("after the 30 days, may the new reader give that grant a later end date?", NEW, one_payment, later, until + MONTH)],
        overrides={NEW: {"code": SAYS_YES}, OTHER: {"code": SAYS_YES}}, last_block_at=until + 1)}


def eerc(url):
    token = T["avalanche_eERC"][1]
    tx = sv.rpc(url, "eth_getTransactionByHash", [json.load(open("pinned.json"))["avalanche_eERC"]])
    owner, receiver, key = sv.addr(ask(url, token, "owner()")), "0x" + tx["input"][34:74], ask(url, token, "auditorPublicKey()")[2:]
    other_key = ask(url, sv.addr(ask(url, token, "registrar()")), "getUserPublicKey(address)", receiver)[2:]
    at = {pad(hex(i)): key[64 * n:64 * n + 64] for n, i in enumerate((10, 11))}  # where the token keeps the auditor's key
    assert all(sv.rpc(url, "eth_getStorageAt", [token, "0x" + i, "latest"])[2:] == v for i, v in at.items())

    def attempt(label, by, data, block, written=None):
        body = [{"from": by, "to": token, "data": data}, block] + ([{token: {"stateDiff": {"0x" + i: "0x" + written[64 * n:64 * n + 64] for n, i in enumerate(at)}}}] if written else [])
        got = sv.fetch(url, {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": body})
        if "error" in got and not got["error"].get("data"):
            raise RuntimeError(f"{url}: {got['error']}")
        return answer(label, "result" in got, got.get("result") or got["error"]["data"])

    before, change = hex(int(tx["blockNumber"], 16) - 1), sel("setAuditorPublicKey(address)") + pad(receiver)
    return {"server": name_of(url), "steps": [
        attempt("a real payment, on the block before it happened", tx["from"], tx["input"], before),
        attempt("the same payment with the auditor's own key written in again", tx["from"], tx["input"], before, key),
        attempt("the same payment with another account's key in its place", tx["from"], tx["input"], before, other_key),
        attempt("someone who is not the owner changes the auditor", receiver, change, "latest"), attempt("the owner changes the auditor", owner, change, "latest")]}


def eerc_named():
    """Every private payment names the auditor it was encrypted for."""
    n = sv.NETS["avalanche_eERC"]
    rows, now = sv.fetch(n["scan"])["result"], sv.addr(ask(n["rpcs"][0], T["avalanche_eERC"][1], "auditor()"))
    return f"{sum(sv.addr(r['topics'][3]) == now for r in rows)} of {len(rows)}"


def rayls(url):
    listed = addresses(url, REGISTRY, "getAuditorAccounts()")
    auditor, owner = next(a for a in listed if int(ask(url, REGISTRY, "isAuditor(address)", a), 16)), sv.addr(ask(url, REGISTRY, "owner()"))
    past = sv.RAYLS_API.split("/api")[0] + f"/api?module=logs&action=getLogs&fromBlock=0&toBlock=latest&address={REGISTRY}&topic0="  # the node doesn't keep old events
    changes = [[time.strftime("%Y-%m-%d", time.gmtime(int(l["timeStamp"], 16))), s.split("(")[0]]
               for s in ("AuditorAdded(address,address)", "AuditorKeyGiven(address,address)", "AuditorPublicKeySet(address,bytes)") for l in sv.fetch(past + topic(s))["result"]]
    key = ask(url, REGISTRY, "auditorPublicKey()")[130:]
    # Only Rayls has the real key, so a meaningless placeholder stands in for the new account's key and its copy of the reading key.
    replace = lambda label, by: (label, by, REGISTRY, "setAuditorPublicKey(bytes,bytes,bytes,bytes)", (b"", b"", b"", b""))
    return {"server": name_of(url), "auditor_list_changes": sorted(changes),
            "reading_key_is_the_one_the_registry_was_created_with": len(key) > 2000 and key in sv.rpc(url, "eth_getTransactionByHash", [REGISTRY_CREATED])["input"],
            "steps": run(url, [
                ("someone else adds an account", OTHER, REGISTRY, "addAuditor(address)", (NEW,)), ("the owner adds an account", owner, REGISTRY, "addAuditor(address)", (NEW,)),
                ("an auditor adds an account", auditor, REGISTRY, "addAuditor(address)", (NEW,)), ("the new account publishes a key of its own", NEW, REGISTRY, "setPersonalKey(bytes)", (b"\1" * 1184,)),
                ("is the new account an auditor yet?", OTHER, REGISTRY, "isAuditor(address)", (NEW,)),
                ("the auditor gives it a copy of the reading key", auditor, REGISTRY, "giveAuditorKey(address,bytes,bytes)", (NEW, b"\1" * 1088, b"\1" * 92)),
                ("is the new account an auditor now?", OTHER, REGISTRY, "isAuditor(address)", (NEW,)), ("is the first auditor still one?", OTHER, REGISTRY, "isAuditor(address)", (auditor,)),
                replace("the first auditor replaces the reading key", auditor), replace("the new auditor replaces the reading key", NEW), replace("the owner replaces the reading key", owner),
                ("the owner imports an auditor", owner, REGISTRY, "importAuditor(address,bytes,bytes,bytes)", (OTHER, b"", b"", b""))])}


def main():
    servers = lambda net, own: sv.NETS[net]["rpcs"][:1] + ([os.environ[own]] if own in os.environ else [])
    jobs = {"cUSDC": (zama, servers("ethereum_zama_cUSDC", "ETHEREUM_RPC")), "fUSDC": (fhenix, servers("arbitrum_fhenix_fUSDC", "ARBITRUM_RPC")),
            "eUSDC": (eerc, servers("avalanche_eERC", "AVALANCHE_RPC")), "Enygma Public, testnet": (rayls, [RAYLS])}
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        named = pool.submit(eerc_named)
        running = {k: [pool.submit(f, u) for u in urls] for k, (f, urls) in jobs.items()}
        res = {k: [j.result() for j in v] for k, v in running.items()}
        res["eUSDC, private payments that name today's auditor"] = named.result()
    for k in ("cUSDC", "fUSDC", "eUSDC"):
        if len(res[k]) == 2:
            res[k + ", both servers agree"] = res[k][0]["steps"] == res[k][1]["steps"]
    assert res["eUSDC"][0]["steps"][0][1] == "went through", "control failed: the untouched payment must work"
    stamp = time.strftime("%Y-%m-%dT%H-%MZ", time.gmtime())
    json.dump({"run_utc": stamp, **res}, open(f"{sys.argv[1] if len(sys.argv) > 1 else 'data'}/new-reader-{stamp}.json", "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        sys.exit(re.sub(r"(https?://[^/\s]+)\S*", r"\1", str(e)))
