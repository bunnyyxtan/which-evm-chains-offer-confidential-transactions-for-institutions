"""What does Tempo's main network show about its zones? Read only, nothing is sent.

A Tempo zone is a private chain. Money goes in and out through a contract on Tempo's main network, called the portal, and anyone can read it.
For every zone registered there, this script reads all deposits and withdrawals and counts what is in the open.
Then it asks the zone server named in Tempo's docs for data without a key.
It saves totals and one example of each kind. It names no account and matches no deposit to a withdrawal.

Checks: the deposit numbers must run from 1 to the contract's own count without a gap. For every token, the deposits minus the
withdrawals must equal what the contract holds. For the zone Tempo's docs name, a second server run by another company must give the
same count, the same two examples and the same records in 200 windows of 100 blocks, spread over the whole period.
Usage: python tempo_zone.py data [block]     the newest block, or an older one to repeat a result. The file is named after its time.
"""
import collections, json, pathlib, sys, time, urllib.error, urllib.request
import full_history as fh
import stranger_view as sv
from keccak import sel

TEMPO, SECOND = "https://rpc.tempo.xyz", "https://tempo.drpc.org"
fh.SERVER["TEMPO"] = (TEMPO, 100_000)
FACTORY, FIRST = "0x5AF2000000000000000000000000000000000000", 35_816_964  # the block in which the first portal appeared
IN = fh.topic("DepositMade(bytes32,address,address,uint128,uint128,uint256,bytes32,uint8,bytes,bytes12,bytes16,address,uint64)")
OUT = fh.topic("WithdrawalProcessed(address,bytes32,address,uint128,bool)")
CAME_BACK = fh.topic("WithdrawalBounceBack(bytes32,uint64,address,uint128,uint64)")  # it goes back into the zone and gets a deposit number
REFUSED = fh.topic("DepositBounceBack(address,address,uint128,uint128)")
WINDOWS = 200  # the second server searches 100 blocks at a time for free
NAMED_IN_DOCS = 2  # tempo.com/docs/zones/guides/read-and-reconcile.md, "For the mainnet Zone (Zone 2)"
ZONE_SERVER = "https://api.tempo.xyz/rpc/421700002"


def call(to, signature, arg="", at="latest", server=TEMPO):
    return sv.rpc(server, "eth_call", [{"to": to, "data": sel(signature) + arg}, at])


def hidden_part(data):
    """The encrypted receiver and memo of a deposit, as hex."""
    start = fh.word(data, 6) // 32
    return data[2 + 64 * (start + 1):][:2 * fh.word(data, start)]


def unreadable(deposit):
    """64 bytes of cipher text, which Tempo's contract describes as receiver and memo. A plain address would start with 12 empty bytes."""
    text = hidden_part(deposit[4])
    return len(text) == 128 and not text.startswith("0" * 24) and deposit[3][2][-40:] not in text


def read_zone(i, end):
    at = hex(end)
    portal = sv.addr("0x" + call(FACTORY, "zones(uint32)", format(i, "064x"), at)[2 + 64 * 2:][:64])
    rows = collections.defaultdict(list)
    for r in fh.records("TEMPO", portal, [[IN, OUT, CAME_BACK, REFUSED]], FIRST, end):
        rows[r[3][0]].append(r)
    count = int(call(portal, "depositCount()", at=at), 16)
    assert sorted([fh.word(r[4], 10) for r in rows[IN]] + [fh.word(r[4], 2) for r in rows[CAME_BACK]]) == list(range(1, count + 1)), "a deposit is missing"
    holds = collections.Counter()
    for r in rows[IN]:
        holds[fh.word(r[4], 0)] += fh.word(r[4], 1)
    for r in rows[OUT]:
        holds[fh.word(r[4], 0)] -= fh.word(r[4], 1) * fh.word(r[4], 2)  # the last field is 0 when the payout failed and the money stayed
    for r in rows[REFUSED]:
        holds[fh.word(r[4], 0)] -= fh.word(r[4], 1) + fh.word(r[4], 2)
    for token, n in holds.items():
        assert n == int(call("0x" + format(token, "040x"), "balanceOf(address)", portal[2:].rjust(64, "0"), at), 16), "deposits minus withdrawals is not what the contract holds"
    codes = {r[3][2] for r in rows[OUT]}
    failed = sum(1 for r in rows[OUT] if not fh.word(r[4], 2))
    assert failed == len(rows[CAME_BACK]), "a failed withdrawal did not come back"
    res = {"portal": portal, "deposits": len(rows[IN]), "withdrawals": len(rows[OUT]), "withdrawals_that_failed_and_came_back": failed, "deposits_refused": len(rows[REFUSED]),
           "own_count_of_the_contract": count, "tokens_whose_balance_matches": len(holds),
           "deposits_with_payer_token_and_amount_in_the_open": sum(1 for r in rows[IN] if int(r[3][2], 16) and fh.word(r[4], 0) and fh.word(r[4], 1)),
           "deposits_with_receiver_and_memo_encrypted": sum(map(unreadable, rows[IN])),
           "withdrawals_with_receiver_token_and_amount_in_the_open": sum(1 for r in rows[OUT] if int(r[3][1], 16) and fh.word(r[4], 0) and fh.word(r[4], 1)),
           "withdrawals_with_a_code_in_place_of_the_payer": sum(1 for r in rows[OUT] if int(r[3][2], 16)), "different_codes": len(codes)}
    if rows[IN]:
        first = int(sv.rpc(TEMPO, "eth_getBlockByNumber", [hex(rows[IN][0][0]), False])["timestamp"], 16)
        res["first_deposit"] = time.strftime("%Y-%m-%d", time.gmtime(first))
    if i == NAMED_IN_DOCS:  # number 1,000 of each kind, so every run shows the same two
        res["named_in_tempos_docs"] = True
        res["examples"] = {"deposit": rows[IN][999][2], "withdrawal": rows[OUT][999][2]}
        res["records_the_second_server_confirmed"] = second_opinion(portal, end, count, rows, res["examples"])
    return res


def second_opinion(portal, end, count, rows, examples):
    assert int(call(portal, "depositCount()", at=hex(end), server=SECOND), 16) == count, "the second server counts differently"
    mine = sorted(r for rs in rows.values() for r in rs)
    starts = [mine[0][0] + (end - 99 - mine[0][0]) * k // (WINDOWS - 1) for k in range(WINDOWS)]
    theirs = sorted(fh.slim(l) for a in starts for l in sv.rpc(
        SECOND, "eth_getLogs", [{"address": portal, "topics": [[IN, OUT, CAME_BACK, REFUSED]], "fromBlock": hex(a), "toBlock": hex(a + 99)}]))
    assert theirs and theirs == [r for r in mine if any(a <= r[0] <= a + 99 for a in starts)], "the second server shows other records"
    for tx in examples.values():
        logs = [fh.slim(l) for l in sv.rpc(SECOND, "eth_getTransactionReceipt", [tx])["logs"] if l["address"].lower() == portal]
        assert logs and [r for r in logs if r[3][0] in (IN, OUT)] == [r for r in mine if r[2] == tx and r[3][0] in (IN, OUT)], "the second server shows another example"
    return len(theirs)


def knock(url):
    """What a visitor without a key gets for four ordinary questions, with the server's own reason."""
    got = {}
    for method, params in (("eth_chainId", []), ("eth_blockNumber", []), ("eth_getBlockByNumber", ["latest", True]), ("eth_getLogs", [{"fromBlock": "latest", "toBlock": "latest"}])):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, body, sv.UA), timeout=30) as r:
                got[method] = r.status
        except urllib.error.HTTPError as e:
            got[method] = f"HTTP {e.code}, {json.load(e)['error']['code']}"
    return got


def main():
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "data")
    end = int(sys.argv[2]) if len(sys.argv) > 2 else int(sv.rpc(TEMPO, "eth_blockNumber", []), 16) - 20  # a little behind, so both servers have it
    zones = int(call(FACTORY, "nextZoneId()", at=hex(end)), 16) - 1
    res = {"last_block": end, "servers": [TEMPO, SECOND], "zones": {str(i): read_zone(i, end) for i in range(1, zones + 1)},
           "the_server_of_zone_2_asked_without_a_key": {"server": ZONE_SERVER, "answers": knock(ZONE_SERVER)}}
    read_up_to = time.gmtime(int(sv.rpc(TEMPO, "eth_getBlockByNumber", [hex(end), False])["timestamp"], 16))
    res = {"last_block_utc": time.strftime("%Y-%m-%dT%H-%MZ", read_up_to), "run_utc": time.strftime("%Y-%m-%dT%H-%MZ", time.gmtime()), **res}
    json.dump(res, open(out / f"tempo-zone-{res['last_block_utc']}.json", "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
