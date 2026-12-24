"""What do the public records of four live tokens show over their whole history?

For cUSDC, fUSDC, eUSDC and p.USDC.e this reads every private transfer, deposit and withdrawal since the token was created.
1. In how many private transfers can both addresses be read?
2. How many payer and receiver pairs came up more than once?
3. How many hidden amounts follow from the deposits and withdrawals alone?

For 3, every account starts at zero and can't go below zero, and deposits and withdrawals are public. So each hidden amount has a
smallest and a largest value that fits the records. Where the two are equal the amount is known, with no encryption broken. The range
can be wider than it has to be, never narrower, so the count of known amounts is a lower limit.
The script stops if an account's records don't add up. This part covers a period in which they do for all four tokens, up to
30 November 2026.

Checks: the deposits minus the withdrawals must equal what each contract holds, every new private coin must have a public deposit
behind it, and the withdrawals shown must equal the USDC paid out. The method must also get hidden amounts right that I know, made-up
ones and a tenth of the real public ones.
Prints and saves totals only. It names no account, no pair and no payment.

Usage: python full_history.py data                 everything up to now, about a minute on Alchemy
       python full_history.py data <saved .json>   the same blocks as that run, to compare the two
It takes thousands of searches, more than the free servers I tried would do. So first set ETHEREUM_RPC, ARBITRUM_RPC and AVALANCHE_RPC to
servers of your own (I used Alchemy), and if yours allows fewer blocks per search, ETHEREUM_SPAN and so on. COTI's own node needs nothing.
Only the name of a server is saved, because the full address can hold a key.
"""
import concurrent.futures as cf
import hashlib, json, os, pathlib, random, sys, time, urllib.parse
from collections import Counter, defaultdict

import stranger_view as sv
from keccak import keccak256

INF = float("inf")
AMOUNTS_UNTIL = 1796083200  # 1 December 2026, 00:00 UTC
BRIDGE = "0x29334fc23ffa2c44af1b372336c2296591eadd86"  # COTI PrivacyBridgeUSDCe, the only account ever granted the token's minter role
COTI_USDC = "0xf1feebc4376c68b7003450ae66343ae59ab37d3c"

topic = lambda s: "0x" + keccak256(s.encode()).hex()
pad = lambda a: "0x" + a[2:].lower().rjust(64, "0")
word = lambda data, i: int(data[2 + 64 * i:66 + 64 * i], 16)
who = lambda t: None if t == sv.ZERO else sv.addr(t)  # None stands for outside the token

PAID = topic("Transfer(address,address,uint256)")
UNWRAPPED = [topic("UnwrapFinalized(address,bytes32,uint64)"), topic("UnwrapFinalized(address,bytes32,bytes32,uint64)")]
CLAIMED = topic("ClaimedUnshielded(address,bytes32,bytes32,uint64)")
EERC_IN, EERC_OUT = topic("Deposit(address,uint256,uint256,uint256)"), topic("Withdraw(address,uint256,uint256,uint256[7],address)")
COTI_IN, COTI_OUT = topic("Deposit(address,uint256,uint256)"), topic("Withdraw(address,uint256,uint256)")

SERVER = {n: (os.environ.get(n + "_RPC", url), int(os.environ.get(n + "_SPAN", span))) for n, url, span in (  # address, blocks per search
    ("ETHEREUM", None, 50_000), ("ARBITRUM", None, 20_000_000), ("AVALANCHE", None, 10_000), ("COTI", "https://mainnet.coti.io/rpc", 250_000))}


def kept(key, read):
    """Keeps every finished download in cache/, so a run that stops halfway only reads what is missing. Delete the folder to start over."""
    path = pathlib.Path("cache") / (hashlib.sha256(json.dumps(key).encode()).hexdigest()[:32] + ".json")
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        part = path.with_suffix(".part")
        part.write_text(json.dumps(read()))
        part.replace(path)
    return json.loads(path.read_text())


def rpc(net, method, params):
    try:
        return sv.rpc(SERVER[net][0], method, params)
    except RuntimeError as e:  # your own server's address can hold a key, so it stays out of the message
        raise RuntimeError(f"{net} {method}: {str(e).split(': ', 1)[-1][:200]}") from None


def slim(l):
    return [int(l["blockNumber"], 16), int(l["logIndex"], 16), l["transactionHash"], [t for t in l["topics"] if t], l["data"]]  # explorers add empty topics


def records(net, address, topics, lo, hi):
    """Every matching record in chain order. A window that fails stops the run, so no gap goes unnoticed."""
    server, span = SERVER[net]
    read = lambda a: kept([server, address, topics, a, min(a + span - 1, hi)], lambda: [slim(l) for l in rpc(
        net, "eth_getLogs", [{"address": address, "topics": topics, "fromBlock": hex(a), "toBlock": hex(min(a + span - 1, hi))}])])
    with cf.ThreadPoolExecutor(24) as pool:
        return sorted(l for part in pool.map(read, range(lo, hi + 1, span)) for l in part)


def block_at(net, moment, hi):
    """First block at or after a moment."""
    lo = 0
    while lo < hi:
        mid = (lo + hi) // 2
        if int(kept([net, mid], lambda: rpc(net, "eth_getBlockByNumber", [hex(mid), False])["timestamp"]), 16) < moment:
            lo = mid + 1
        else:
            hi = mid
    return lo


def erc7984(net, chain, token, first, payouts, handle_and_amount):
    """cUSDC and fUSDC follow the same standard. The amount of a deposit is the plain USDC paid in the same transaction."""
    def read(end):
        own = records(net, token, [[sv.ERC7984, *payouts]], first, end)
        paid = records(net, sv.CIRCLE_USDC[chain], [[PAID], None, pad(token)], first, end)
        left = records(net, sv.CIRCLE_USDC[chain], [[PAID], pad(token)], first, end)
        public, new = defaultdict(list), defaultdict(list)
        for l in paid:
            public[l[2]].append(word(l[4], 0))
        moves = [l for l in own if l[3][0] == sv.ERC7984]
        for l in moves:
            if who(l[3][1]) is None:
                new[l[2]].append(l[1])
        out = dict(handle_and_amount(l) for l in own if l[3][0] != sv.ERC7984)
        if sum(out.values()) != sum(word(l[4], 0) for l in left):
            raise RuntimeError(f"{net}: the withdrawals shown don't add up to the USDC paid out")

        def amount(l):
            if who(l[3][1]) is None and len(new[l[2]]) == len(public[l[2]]):  # the first new coin goes with the first payment, and so on
                return public[l[2]][new[l[2]].index(l[1])]
            return out.get(l[3][3]) if who(l[3][2]) is None else None
        return [(l[0], who(l[3][1]), who(l[3][2]), amount(l)) for l in moves], own + paid + left, sum(word(l[4], 0) for l in paid) - sum(word(l[4], 0) for l in left)
    return net, sv.CIRCLE_USDC[chain], token, read


def eerc(end):
    own = records("AVALANCHE", sv.EUSDC, [[EERC_IN, EERC_OUT, sv.EERC]], 64_500_000, end)
    if any(word(l[4], 2) != 1 for l in own if l[3][0] == EERC_IN):
        raise RuntimeError("a second currency was deposited, so the amounts can't be added up")
    move = {EERC_IN: lambda l: (None, who(l[3][1]), word(l[4], 0)), EERC_OUT: lambda l: (who(l[3][1]), None, word(l[4], 0)), sv.EERC: lambda l: (who(l[3][1]), who(l[3][2]), None)}
    moves = [(l[0], *move[l[3][0]](l)) for l in own]
    return moves, own, sum(a if s is None else -a for _, s, r, a in moves if a is not None)


def coti(end):
    """The bridge makes and burns the coins. A withdrawal first moves the coins to the bridge, so it is counted once, as the wallet's."""
    token = sv.NETS["coti_pUSDCe"]["token"]
    bridge, own = records("COTI", BRIDGE, [[COTI_IN, COTI_OUT]], 0, end), records("COTI", token, [[sv.COTI]], 0, end)
    ins, outs = ({l[2]: l for l in bridge if l[3][0] == t} for t in (COTI_IN, COTI_OUT))
    moves = []
    for l in own:
        s, r = who(l[3][1]), who(l[3][2])
        if r == BRIDGE and l[2] in outs:
            continue
        if r is None:
            moves.append((l[0], who(outs[l[2]][3][1]), None, word(outs[l[2]][4], 0)))
        else:
            moves.append((l[0], s, r, word(ins[l[2]][4], 1) if s is None else None))
    return moves, bridge + own, sum(word(l[4], 1) for l in ins.values()) - sum(word(l[4], 0) for l in outs.values())


TOKENS = {"cUSDC": erc7984("ETHEREUM", 1, sv.NETS["ethereum_zama_cUSDC"]["token"], 24_096_697, UNWRAPPED, lambda l: ("0x" + l[4][2:66], word(l[4], 1))),
          "fUSDC": erc7984("ARBITRUM", 42161, sv.NETS["arbitrum_fhenix_fUSDC"]["token"], 0, [CLAIMED], lambda l: (l[3][3], word(l[4], 0))),
          "eUSDC": ("AVALANCHE", sv.CIRCLE_USDC[43114], sv.EUSDC, eerc), "p.USDC.e": ("COTI", COTI_USDC, BRIDGE, coti)}


def bounds(moves):
    """Smallest and largest amount of each move, given that no account ever goes below zero. A move is (from, to, amount or None)."""
    lo, hi = [a or 0 for _, _, a in moves], [INF if a is None else a for _, _, a in moves]
    mine = defaultdict(list)
    for i, (s, r, _) in enumerate(moves):
        if s != r:
            mine[s].append((i, -1))
            mine[r].append((i, +1))
    mine.pop(None, None)
    todo = set(mine)
    while todo:
        again = set()
        for account in todo:
            most, steps = 0, []  # the most the account can hold after each of its moves
            for i, way in mine[account]:
                most += hi[i] if way > 0 else -lo[i]
                steps.append(most)
            spare = INF  # the least of those from here on, so a move can't be tighter than this
            for (i, way), most in zip(reversed(mine[account]), reversed(steps)):
                spare = min(spare, most)
                if spare == INF:
                    continue
                if spare < 0:
                    raise RuntimeError("the records don't fit: an account would go below zero")
                if way < 0 and lo[i] + spare < hi[i]:
                    hi[i] = lo[i] + spare
                    again.add(moves[i][1])
                if way > 0 and hi[i] < INF and hi[i] - spare > lo[i]:
                    lo[i] = hi[i] - spare
                    again.add(moves[i][0])
        todo = again - {None}
    return lo, hi


def hold_out(moves):
    """Hides a tenth of the public amounts and counts how often the real one lies in the range the method gives."""
    known = [i for i, m in enumerate(moves) if m[2] is not None]
    hide = set(random.Random(1).sample(known, len(known) // 10))
    lo, hi = bounds([(s, r, None if i in hide else a) for i, (s, r, a) in enumerate(moves)])
    return {"public_amounts_hidden": len(hide), "real_amount_in_range": sum(lo[i] <= moves[i][2] <= hi[i] for i in hide)}


def findings(moves, cut):
    inside = [m for m in moves if m[1] and m[2]]
    two = Counter(m[1:3] for m in inside if m[1] != m[2])
    early = [m[1:] for m in moves if m[0] < cut]
    lo, hi = bounds(early)
    pay = [i for i, (s, r, _) in enumerate(early) if s and r and s != r]
    exact = [i for i in pay if lo[i] == hi[i] > 0]
    ins, outs = [m for m in moves if m[1] is None], [m for m in moves if m[2] is None]
    return {"private_transfers_with_both_addresses_readable": len(inside), "between_two_different_addresses": two.total(), "pairs": len(two),
            "pairs_that_paid_more_than_once": sum(n > 1 for n in two.values()), "pairs_that_paid_five_times_or_more": sum(n > 4 for n in two.values()),
            "deposits": len(ins), "deposits_with_public_amount": sum(m[3] is not None for m in ins),
            "withdrawals": len(outs), "withdrawals_with_public_amount": sum(m[3] is not None for m in outs),
            "until_30_november": {"between_two_different_addresses": len(pay), "exact_amount_follows": len(exact), "pairs_in_those": len({early[i][:2] for i in exact}),
                                  "of_those_above_1_dollar": sum(lo[i] >= 10**6 for i in exact), "a_smallest_amount_above_zero_follows": sum(lo[i] > 0 for i in pay),
                                  "must_be_zero": sum(hi[i] == 0 for i in pay), **hold_out(early)}}


def check():
    a, b, c = "abc"
    assert bounds([(None, a, 50), (a, b, None), (b, None, 50)]) == ([50, 50, 50], [50, 50, 50])
    assert bounds([(None, a, 50), (a, b, None), (b, None, 20)]) == ([50, 20, 20], [50, 50, 20])
    assert bounds([(None, a, 50), (None, b, 50), (a, b, None), (b, None, 20)])[0][2] == 0  # b could pay out of its own deposit
    small = findings([(1, None, a, 50), (2, a, b, None), (3, b, None, 50), (9, a, b, None)], 5)
    assert (small["pairs_that_paid_more_than_once"], small["until_30_november"]["exact_amount_follows"]) == (1, 1), small
    rnd = random.Random(7)
    for _ in range(300):
        held, moves = Counter(), []
        for _ in range(14):
            s, r = rnd.choice([None, a, b, c]), rnd.choice([None, a, b, c])
            if s != r:
                x = rnd.randint(0, 9) if s is None else rnd.randint(0, held[s])
                held.update({r: x})
                held.subtract({s: x})
                moves.append((s, r, x))
        lo, hi = bounds([(s, r, None if s and r else x) for s, r, x in moves])
        assert all(l <= m[2] <= h for l, m, h in zip(lo, moves, hi)), moves


def look(name, end):
    net, dollar, holder, read = TOKENS[name]
    if end is None:
        end = int(rpc(net, "eth_blockNumber", []), 16) - 20
    holds = int(kept([SERVER[net][0], dollar, holder, end], lambda: rpc(net, "eth_call", [{"to": dollar, "data": "0x70a08231" + pad(holder)[2:]}, hex(end)])), 16)
    moves, raw, left = read(end)
    if left != holds:
        raise RuntimeError(f"{name}: deposits minus withdrawals give {left}, but the contract holds {holds}")
    if any(m[3] is None for m in moves if m[1] is None):
        raise RuntimeError(f"{name}: a new coin has no public deposit behind it")
    found = findings(moves, block_at(net, AMOUNTS_UNTIL, end))
    if found["until_30_november"]["public_amounts_hidden"] != found["until_30_november"]["real_amount_in_range"]:
        raise RuntimeError(f"{name}: a real amount lies outside the range worked out for it")
    return {"last_block": end, "server": urllib.parse.urlsplit(SERVER[net][0]).hostname, "records": len(raw),
            "fingerprint": hashlib.sha256(json.dumps(sorted(raw)).lower().encode()).hexdigest(), "contract_holds_usdc": holds / 1e6, **found}


def main(out, saved=None):
    check()
    if missing := [n + "_RPC" for n, (url, _) in SERVER.items() if not url]:
        sys.exit("Set " + ", ".join(missing) + " first, see the top of this file")
    ends = {k: v["last_block"] for k, v in json.load(open(saved))["results"].items()} if saved else {}
    with cf.ThreadPoolExecutor(4) as pool:
        jobs = {name: pool.submit(look, name, ends.get(name)) for name in TOKENS}
        results = {name: job.result() for name, job in jobs.items()}
    total = sum(r["private_transfers_with_both_addresses_readable"] for r in results.values())
    stamp = time.strftime("%Y-%m-%dT%H-%MZ", time.gmtime())
    json.dump({"run_utc": stamp, "private_transfers": total, "results": results}, open(f"{out}/full-history-{stamp}.json", "w"), indent=1)
    print(json.dumps(results, indent=1), f"\n{total} private transfers")


if __name__ == "__main__":
    main(*sys.argv[1:])
