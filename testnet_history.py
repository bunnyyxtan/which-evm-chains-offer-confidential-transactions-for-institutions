"""What does the whole history of Rayls' Enygma Public testnet show?

Reads every record of the three pools and of the account registry since they were created, and every transaction behind them.
1. Does the address, spend key or view key of a registered account stand in a private payment? The same search on deposits and
   withdrawals, which do name an account, shows that it finds them.
2. Which addresses stand in the payments at all?
3. How many coins (Rayls calls them notes) had gone into the pool before a payment, and how many accounts had made a deposit by then?
   At most, the payer hides among those. Coins that were spent since still count, because the records don't say which ones are.
4. What does timing show? How soon after a deposit do payments follow, and how often does a withdrawal go to the account that
   made the last deposit?
5. Does the public fee follow from public numbers?

A private payment here is a transaction in which every call is a private transfer. Deposits, withdrawals, trades and other public
actions, such as minting a test item, are left out, also when they pay their fee privately.
Prints and saves totals, and the hashes of the payments it read. It names no account and lists no guess.

Usage: python testnet_history.py mine                 everything up to now, about 6 minutes
       python testnet_history.py mine <saved .json>   the same blocks as that run
"""
import bisect, concurrent.futures as cf, json, random, sys, time
from collections import Counter, defaultdict
from datetime import datetime, timezone

import stranger_view as sv
from full_history import kept, slim, topic, word

NODE = "https://testnet-rpc.rayls.com"  # Rayls' own node. It keeps old transactions, but not their events, so those come from the explorer
EXPLORER = sv.RAYLS_API.split("/api")[0] + "/api?module=logs&action=getLogs"
REGISTRY = "0xa473291ffb33e2276f364fae169f03c4406719e9"
POOLS = {a.lower() for a in sv.RAYLS_VAULTS.values()}
MARKETS = {"0x6980b68ba0e43636deca7335360a8c2915acdd40", "0x2b9212d4ed97cc39476cf5b8b952b2dc3f4f78a3",  # private swaps
           "0x20df5ba54349a4b88a9ec036506ab962f8b93e0e", "0x7a79a9667b62a3f4020b828f4c9fea1a982e922e"}  # private swaps, auction house
OPENED = 1794441600    # 12 November 2026, https://www.rayls.com/blog/rayls-enygma-public-testnet-pilot
DECEMBER = 1796083200  # 1 December 2026
DAY = 86400

NEW_COIN, SPENT_COIN = topic("Commitment(uint256,uint256)"), topic("Nullifier(uint256,uint256,uint256)")
REGISTERED = topic("UserRegistered(address,uint256,bytes,bytes,bytes)")
MOVED = topic("Transfer(address,address,uint256)")
PRICE = topic("PriceUsed(address,uint256,uint256,uint256)")
FEE = "0xbac534ed273a49035167614a22829758f52abba786d3ee3f6fd577323da5ed7b"  # FeeSettled: total, relayer's part, treasury's part
PAID_OUT = {"0xa96e2506faef44a4c72b6ef256b777774d2e569a022e8dc4e8fad0f71e39484f",  # PartialWithdrawal
            "0x648ae074e8c7e2b5c75fc82672c363a1b0fa293a1ce08cba5e9dbeec37eb8ae8"}  # PaidOut
PRIVATE_TRANSFER = "0xaacd552c"  # transferV2
DEPOSITS = {"0x94ca3cef", "0xb76080b2", "0xc4b3d45c", "0x97bc3503"}  # depositV2, depositWithAuthorization, depositWithPermit, depositNftV2
SEVERAL, RELAYED, FORWARDED = "0x82ad56cb", "0x28fbd055", "0x84123b36"  # calls that hold other calls
SIGNED = {"0xe2076320", "0xe9a7d5e3"}  # the same, for a request that a wallet signed. The second takes the fee in a token


def records(address, lo, hi):
    """Every record of a contract. The explorer gives 1,000 at most and doesn't say when it stops short, so a full list is split in two."""
    def read():
        rows = sv.fetch(f"{EXPLORER}&fromBlock={lo}&toBlock={hi}&address={address}")["result"]
        if not isinstance(rows, list):
            raise RuntimeError(f"the explorer gave no list for blocks {lo} to {hi}")
        return [slim(l) + [int(l["timeStamp"], 16)] for l in rows]
    rows = kept([address, lo, hi], read)
    if len(rows) < 1000:
        return rows
    mid = (lo + hi) // 2
    return records(address, lo, mid) + records(address, mid + 1, hi)


def transactions(hashes):
    """Sender, target, input and gas price of up to 25 transactions."""
    got = sv.fetch(NODE, [{"jsonrpc": "2.0", "id": i, "method": "eth_getTransactionByHash", "params": [h]} for i, h in enumerate(hashes)])
    rows = {t["result"]["hash"]: [t["result"][k] for k in ("from", "to", "input", "gasPrice")] for t in got}
    if set(rows) != set(hashes):
        raise RuntimeError("the node left out a transaction")
    return rows


def events(tx):
    """Every event of a transaction, as [contract, topics, data]."""
    rows, more = [], ""
    while True:
        d = sv.fetch(f"{sv.RAYLS_API}/transactions/{tx}/logs{more}")
        rows += [[l["address"]["hash"].lower(), [t for t in l["topics"] if t], l["data"]] for l in d["items"]]
        if not d.get("next_page_params"):
            return rows
        more = "?" + "&".join(f"{k}={v}" for k, v in d["next_page_params"].items())


def calls(to, data):
    """Unpacks a transaction into the calls inside it, as (contract, selector, arguments, whether it only holds other calls)."""
    selector, h = data[:10], data[10:]
    at = lambda i: int(h[64 * i:64 * i + 64] or "0", 16)
    address = lambda i: "0x" + h[64 * i + 24:64 * i + 64]
    blob = lambda i: "0x" + h[64 * (i + 1):64 * (i + 1) + 2 * at(i)]
    inner = []
    if selector in (SEVERAL, RELAYED):  # a list of contracts and calls, in the first case with a flag between the two
        start = at(0) // 32 + 1
        for i in range(at(start - 1)):
            item = start + at(start + i) // 32
            inner.append((address(item), blob(item + at(item + (2 if selector == SEVERAL else 1)) // 32)))
    elif selector in SIGNED:
        item = at(0) // 32
        inner.append((address(item + 1), blob(item + at(item + 6) // 32)))
    elif selector == FORWARDED:
        inner.append((to, blob(at(0) // 32)))
    yield to, selector, h, bool(inner)
    for target, call in inner:
        yield from calls(target, call)


def kind(tx):
    last = [c for c in calls(tx["to"], tx["input"]) if not c[3]]
    targets = {c[0] for c in last}
    if targets <= POOLS and {c[1] for c in last} == {PRIVATE_TRANSFER}:
        return "payment"
    if targets & MARKETS:
        return "trade"
    if any(t[0] in PAID_OUT for _, t, _ in tx["events"]):
        return "withdrawal"
    return "deposit" if any(c[0] in POOLS and c[1] in DEPOSITS for c in last) else "public action"


def shown(tx):
    """All a stranger sees of a transaction, in bytes and in two parts: the call and the events."""
    join = lambda parts: b"|".join(bytes.fromhex(p[2:]) for p in parts)
    return join([tx["from"], tx["to"], tx["input"]]), join([x for contract, topics, data in tx["events"] for x in (contract, *topics, data)])


def public_data(registry):
    """Address, spend key and view key of every account that ever registered. A view key is long, so any 32 bytes of it count."""
    owner = {}
    for l in registry:
        if l[3][0] == REGISTERED:
            account, data = bytes.fromhex(l[3][1][-40:]), l[4]
            at = word(data, 1) // 32
            view = bytes.fromhex(data[2 + 64 * (at + 1):2 + 64 * (at + 1) + 2 * word(data, at)])
            for piece in [account, bytes.fromhex(data[2:66])] + [view[i:i + 32] for i in range(0, len(view), 32)]:
                owner[piece] = account
    return owner


def named(data, owner):
    """The accounts whose address or keys stand anywhere in the data."""
    return {owner[data[i:i + n]] for n in (20, 32) for i in range(len(data) - n + 1) if data[i:i + n] in owner}


def plain_addresses(tx):
    """Everything that looks like an address, whoever it belongs to. An amount is too small to look like one."""
    found, words = {tx["from"], tx["to"]}, []
    for target, _, arguments, _ in calls(tx["to"], tx["input"]):
        found.add(target)
        words += [arguments[i:i + 64] for i in range(0, len(arguments) - 63, 64)]
    for contract, topics, data in tx["events"]:
        found.add(contract)
        words += [t[2:] for t in topics[1:]] + [data[i:i + 64] for i in range(2, len(data) - 63, 64)]
    return found | {"0x" + w[24:] for w in words if 2**96 <= int(w, 16) < 2**160}


def service_accounts(tx):
    """The accounts that run the service: who submits the payment, who signs the token rate and who collects the 15% on a public fee."""
    fee = next((data for _, t, data in tx["events"] if t[0] == FEE), None)
    signers = {sv.addr(t[1]) for _, t, _ in tx["events"] if t[0] == PRICE}
    collectors = {sv.addr(t[2]) for _, t, data in tx["events"] if fee and t[0] == MOVED and len(t) == 3 and word(data, 0) == word(fee, 2)}
    return {tx["from"]} | signers | collectors


def spread(numbers):
    s = sorted(numbers)
    return {"lowest": s[0], "quarter": s[len(s) // 4], "median": s[len(s) // 2], "three_quarters": s[3 * len(s) // 4], "highest": s[-1]}


def crowd(payments, coins):
    """Coins that went into the pool before each payment, and accounts named by the deposits among them. With two pools the smaller number counts.
    Rayls' notes say a payment hides among the coins of one tree. Every pool is still in its first tree, which read_all checks."""
    held, people = [], []
    for tx in payments:
        pool = min(tx["pools"], key=lambda p: bisect.bisect_left(coins[p]["blocks"], tx["block"]))
        n = bisect.bisect_left(coins[pool]["blocks"], tx["block"])
        held.append(n)
        people.append(len(set().union(*coins[pool]["owners"][:n])))
    return {"payments": len(payments), "coins": spread(held), "accounts": spread(people)}


def timing(payments, withdrawals, deposits):
    """Deposits are (time, accounts) in order. The control moves each payment back by whole days, and shuffles the withdrawals."""
    times = [t for t, _ in deposits]
    gap = lambda t: t - times[bisect.bisect_left(times, t) - 1]
    share = lambda gaps, limit: round(sum(g <= limit for g in gaps) / len(gaps), 3)
    real = [gap(p["time"]) for p in payments]
    moved = {f"{d}_days_earlier": [gap(p["time"] - d * DAY) for p in payments if p["time"] - d * DAY >= OPENED] for d in (1, 2, 3, 7)}
    guess = [deposits[bisect.bisect_left(times, w["time"]) - 1][1] for w in withdrawals]
    truth = [w["named"] for w in withdrawals]
    hits, rnd = lambda t: sum(bool(g & x) for g, x in zip(guess, t)), random.Random(1)
    luck = [hits(rnd.sample(truth, len(truth))) for _ in range(2000)]
    return {"payments": len(payments), "median_seconds_since_the_last_deposit": spread(real)["median"],
            "within_5_minutes": sum(g <= 300 for g in real), "share_within_5_minutes": share(real, 300), "control_within_5_minutes": {k: share(g, 300) for k, g in moved.items()},
            "withdrawals": len(withdrawals), "went_to_the_last_depositor": hits(truth), "by_luck_on_average": round(sum(luck) / len(luck), 1), "by_luck_at_most": max(luck)}


def fees(payments):
    """Every public fee should be a round gas allowance x gas price x rate, plus 15%."""
    allowances = Counter()
    for tx in payments:
        fee, price = ([l[2] for l in tx["events"] if l[1][0] == t] for t in (FEE, PRICE))
        if fee:
            total, relayer, treasury = (word(fee[0], i) for i in range(3))
            gas = relayer * 10**18 / (int(tx["gas_price"], 16) * word(price[0], 0))
            fits = abs(gas / 100_000 - round(gas / 100_000)) < 1e-6 and total == relayer + treasury and abs(relayer * 15 // 100 - treasury) <= 1
            allowances[round(gas) if fits else "not explained"] += 1
    return {"payments_with_a_public_fee": allowances.total(), "not_explained": allowances.pop("not explained", 0), "gas_allowances": dict(sorted(allowances.items()))}


def check():
    pool, key = sorted(POOLS)[0], b"\x07" * 32
    n = lambda *x: "".join(hex(i)[2:].rjust(64, "0") for i in x)
    call = PRIVATE_TRANSFER[2:] + n(5) + "00" * 28  # 64 bytes, so it needs no filling
    relayed = RELAYED[2:] + n(32, 1, 32, int(pool, 16), 64, 64) + call
    several = SEVERAL + n(32, 1, 32, int(REGISTRY, 16), 1, 96, len(relayed) // 2) + relayed
    got = list(calls(NODE, several))
    assert [(c[0], c[1], c[3]) for c in got] == [(NODE, SEVERAL, True), (REGISTRY, RELAYED, True), (pool, PRIVATE_TRANSFER, False)], got
    tx = {"from": REGISTRY, "to": pool, "input": PRIVATE_TRANSFER + n(5), "events": []}
    assert kind(tx) == "payment" and plain_addresses(tx) == {REGISTRY, pool}
    assert kind({**tx, "input": "0x12345678"}) == "public action"
    owner = {key: b"A", bytes.fromhex(REGISTRY[2:]): b"B"}
    assert named(b"xx" + key + b"x", owner) == {b"A"} and named(b"\x07" * 31, owner) == set()
    call, events = shown({**tx, "events": [[pool, ["0x" + "00" * 32], "0x" + "00" * 32 + key.hex()]]})
    assert (named(call, owner), named(events, owner)) == ({b"B"}, {b"A"})
    a, b, c = {b"A"}, {b"B"}, {b"C"}
    held = crowd([{"pools": {pool}, "block": 10}], {pool: {"blocks": [5, 5, 9, 10, 12], "owners": [a, a, b, c, c]}})
    assert (held["coins"]["median"], held["accounts"]["median"]) == (3, 2), held
    day = OPENED + 7 * DAY
    told = timing([{"time": day + 100}], [{"time": day + 100, "named": a}, {"time": day + 300, "named": a}], [(OPENED - 1, c), (day + 50, a), (day + 200, b)])
    assert (told["median_seconds_since_the_last_deposit"], told["went_to_the_last_depositor"]) == (50, 1), told


def read_all(last):
    with cf.ThreadPoolExecutor(8) as pool:
        windows = [(a, lo, min(lo + 999_999, last)) for lo in range(0, last + 1, 1_000_000) for a in [*sorted(POOLS), REGISTRY]]
        got = list(pool.map(lambda w: (w[0], records(*w)), windows))
        rows = sorted(l + [a] for a, part in got if a != REGISTRY for l in part)
        hashes = list(dict.fromkeys(l[2] for l in rows))
        batches = [hashes[i:i + 25] for i in range(0, len(hashes), 25)]
        sent = {h: t for part in pool.map(lambda b: kept(["transactions", *b], lambda: transactions(b)), batches) for h, t in part.items()}
        spending = list(dict.fromkeys(l[2] for l in rows if l[3][0] == SPENT_COIN))
        logs = dict(zip(spending, pool.map(lambda h: kept(["events", h], lambda: events(h)), spending)))
    txs = {}
    for l in rows:
        sender, to, data, price = sent[l[2]]
        tx = txs.setdefault(l[2], {"hash": l[2], "block": l[0], "time": l[5], "from": sender, "to": to, "input": data, "gas_price": price, "events": logs.get(l[2]), "pools": set(), "adds": 0})
        tx["adds"] += l[3][0] == NEW_COIN
        if l[3][0] == SPENT_COIN:
            assert int(l[3][2], 16) == 0, "a pool has started a second tree, so count each tree on its own"
            tx["pools"].add(l[6])
    return rows, list(txs.values()), [l for a, part in got if a == REGISTRY for l in part]


def main(out, saved=None):
    check()
    last = json.load(open(saved))["last_block"] if saved else int(sv.rpc(NODE, "eth_blockNumber", []), 16) - 100
    rows, txs, registry = read_all(last)
    owner = public_data(registry)
    keys = {k: a for k, a in owner.items() if len(k) == 32}
    senders = {bytes.fromhex(t["from"][2:]) for t in txs if t["events"]}
    if len(senders) != 1:  # someone who sends their own payment must not be taken for the relayer and left out
        raise RuntimeError("more than one account sends transactions that spend a coin")
    for t in txs:
        if t["events"]:
            t["kind"] = kind(t)
            t["call"], t["left"] = (named(part, owner) - senders for part in shown(t))
        else:  # no coin was spent, so it can only be a deposit
            t["kind"], t["call"], t["left"] = "deposit", named(bytes.fromhex(t["input"][2:]), keys), set()
        t["named"] = t["call"] | t["left"]
    pilot = [t for t in txs if t["time"] >= OPENED]
    payments = [t for t in pilot if t["kind"] == "payment"]
    withdrawals = [t for t in pilot if t["kind"] == "withdrawal"]
    deposits = [(t["time"], t["named"]) for t in txs if t["kind"] == "deposit" and t["adds"]]
    coins = {p: {"blocks": [l[0] for l in rows if l[6] == p and l[3][0] == NEW_COIN]} for p in POOLS}
    giver = {t["hash"]: t["named"] if t["kind"] == "deposit" else set() for t in txs}
    for p in POOLS:
        coins[p]["owners"] = [giver[l[2]] for l in rows if l[6] == p and l[3][0] == NEW_COIN]
    plain = sorted(set().union(*(plain_addresses(t) for t in payments)))
    contracts = {a for a in plain if sv.rpc(NODE, "eth_getCode", [a, "latest"]) != "0x"}
    service = set().union(*map(service_accounts, payments)) - contracts
    result = {
        "last_block": last, "records": len(rows), "transactions": len(txs), "accounts_ever_registered": len(set(owner.values())),
        "private_payments": {"since_the_pools_were_created": sum(t["kind"] == "payment" for t in txs), "since_12_november": len(payments), "submitted_by": len({t["from"] for t in payments})},
        "naming_an_account_since_12_november": {k: {"read": len(g), "in_the_call": sum(bool(t["call"]) for t in g), "in_the_events": sum(bool(t["left"]) for t in g)}
                                                for k in ("payment", "trade", "deposit", "withdrawal", "public action")
                                                for g in [[t for t in pilot if t["kind"] == k and t["events"]]]},
        "addresses_in_the_payments": {"contracts": len(contracts), "accounts_that_run_the_service": len(service), "others": len(set(plain) - contracts - service)},
        "crowd": {"since_12_november": crowd(payments, coins), "december": crowd([t for t in payments if t["time"] >= DECEMBER], coins)},
        "timing": {"since_12_november": timing(payments, withdrawals, deposits), "december": timing([t for t in payments if t["time"] >= DECEMBER], [t for t in withdrawals if t["time"] >= DECEMBER], deposits)},
        "fees": fees(payments)}
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%MZ")
    json.dump({"run_utc": stamp, **result, "payments": [t["hash"] for t in payments]}, open(f"{out}/testnet-history-{stamp}.json", "w"), indent=1)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:])
