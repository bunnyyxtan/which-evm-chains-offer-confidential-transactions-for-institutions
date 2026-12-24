"""Who can read a private payment through a Tempo zone, and who can stop one? A local demo.

Tempo's own zone software runs on a local Tempo chain, and setup.sh starts both. On the public network only Tempo's
zone contracts can be read from outside (tempo_zone.py does that), so this shows the part that happens inside a zone.

In part 1 organisations are off, as on the main network in December 2026. Balances in a zone then move only by deposit
and withdrawal, so a private payment is a deposit into someone else's zone account. Part 2 turns organisations on, which
comes with the T15 upgrade, and pays from one zone account to another.

bash setup.sh && python zone.py <output file>    (it needs a fresh zone each time)
"""
import concurrent.futures, datetime, json, pathlib, re, secrets, subprocess, sys, time, urllib.error, urllib.request

MAIN, ZONE, OPERATOR = (f"http://127.0.0.1:{p}" for p in (38545, 38544, 39545))  # ZONE is the server users get
IN_MAIN, IN_ZONE, IN_OPERATOR = "http://localhost:8545", "http://tz-zone:8544", "http://tz-zone:9545"  # same, in Docker
PHRASE = "test test test test test test test test test test test junk"  # the public test phrase of local Ethereum tools
PEOPLE = {"zone admin": 0, "payer": 1, "receiver": 2, "other": 3, "supplier": 4, "company admin": 5, "issuer": 9}
GAS_TOKEN = "0x20C0000000000000000000000000000000000000"
POLICIES = "0x403C000000000000000000000000000000000000"
IDENTITY = "0x1c00000000000000000000000000000000000003"
MINT = 9_000_000_000
PAY, OUT, INSIDE, SMALL = 987_654_321, 123_456_789, 345_678_912, 1_000
ERRORS = {"0xc362a96f": "PortalIsPaused()", "0x82b42900": "Unauthorized()", "0x54cfe659": "PolicyForbids()",
          "0xd06221a7": "OrgPolicyForbids()"}  # Tempo's names for them, from its specifications


def try_cast(*args, who=None):
    signer = ["--mnemonic", PHRASE, "--mnemonic-index", str(PEOPLE[who])] if who else []
    return subprocess.run(["docker", "exec", "tz-l1", "cast", *map(str, args), *signer], capture_output=True, text=True)


def cast(*args, who=None):
    done = try_cast(*args, who=who)
    assert done.returncode == 0, f"cast {args[:3]}: {done.stderr[-600:]}"
    return done.stdout.strip()


def ask(url, method, *params, token=None):
    """One question to a chain. Returns (answer, None) or (None, why it was refused)."""
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    headers = {"Content-Type": "application/json"} | ({"X-Authorization-Token": token} if token else {})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body, headers), timeout=20) as reply:
            answer = json.load(reply)
    except urllib.error.HTTPError as e:
        return None, f"HTTP {e.code}"
    if "error" in answer:
        return None, ERRORS.get(str(answer["error"].get("data"))[:10], answer["error"]["message"])
    return answer["result"], None


def sure(url, method, *params):
    answer, refused = ask(url, method, *params)
    assert refused is None, f"{method}: {refused}"
    return answer


def until(check, what, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        got = check()
        if got:
            return got
        time.sleep(0.5)
    raise AssertionError(f"waited {seconds} s for {what}")


pool = concurrent.futures.ThreadPoolExecutor()
address = dict(zip(PEOPLE, pool.map(lambda who: cast("wallet", "address", who=who).lower(), PEOPLE)))
info = json.loads(subprocess.run(["docker", "exec", "tz-zone", "cat", "/tmp/zone/zone.json"],
                                 capture_output=True, text=True, check=True).stdout)
portal, chain, zone_id = info["portal"], info["chainId"], info["zoneId"]


def login(who):
    """The signed pass a zone's server asks for, built as in Tempo's own zone-auth-token recipe."""
    now = int(time.time())
    fields = f"00{zone_id:08x}{chain:016x}{now:016x}{now + 1800:016x}"
    digest = cast("keccak", "0x" + b"TempoZoneRPC".hex().ljust(64, "0") + fields)
    return cast("wallet", "sign", "--no-hash", digest, who=who)[2:] + fields


def height(url):
    return int(sure(url, "eth_blockNumber"), 16)


def send(url, who, to, signature, *args):
    done = json.loads(cast("send", to, signature, *args, "--rpc-url", url, "--json", who=who))
    assert int(done["status"], 16) == 1, signature
    return done


def padded(who):
    return address[who][2:].rjust(64, "0")


def balance_question(asker, owner):
    return {"from": address[asker], "to": coin, "data": "0x70a08231" + padded(owner)}


def held(who, url=OPERATOR):
    return int(sure(url, "eth_call", balance_question(who, who), "latest"), 16)


def deposit(sender, to, token, amount):
    """Returns None once the main chain has taken the deposit, or the main chain's reason for refusing it."""
    done = try_cast("tempo", "zone", "deposit", "--portal", portal, "--token", token, "--amount", amount,
                    "--to", address[to], "--approve", "--rpc-url", IN_MAIN, who=sender)
    short = re.search("deposit reverted: (0x[0-9a-f]{64})", done.stderr)
    if short:
        # From T15 a deposit has to carry at least 900,000 gas, and the tool's own estimate can fall just short of that.
        # The deposit was then sent and failed with nothing moved, so the same one goes out again with more gas.
        send(IN_MAIN, sender, portal, cast("tx", short[1], "input", "--rpc-url", IN_MAIN), "--gas-limit", 2_000_000)
    elif done.returncode:
        code = re.search("reverted: custom error (0x[0-9a-f]{8})", done.stderr)
        assert code, done.stderr[-600:]
        return ERRORS.get(code[1], code[1])


steps = []


def note(step, sender, to, paid, reason, expect):
    """Keeps the outcome of a payment and stops if it is not the expected one, which is True or the reason it is refused."""
    steps.append({"step": step, "from": sender, "to": to, "went through": paid, "reason": reason})
    print(json.dumps(steps[-1]))
    assert expect is True if paid else expect is not True and expect in reason, f"expected {expect}"


def pay_by_deposit(step, sender, to, expect, amount=SMALL):
    """The private payment that works today. It either reaches the receiver's zone account or the money stays put."""
    before, purse = held(to), held(sender, MAIN)
    refused = deposit(sender, to, coin, amount)
    if refused:
        assert (held(to), held(sender, MAIN)) == (before, purse)
        return note(step, sender, to, False, "the main chain refused the deposit, " + refused, expect)
    until(lambda: held(to) == before + amount or held(sender, MAIN) == purse, "the deposit to arrive or come back", 60)
    paid = held(to) == before + amount
    assert held(sender, MAIN) == purse - (amount if paid else 0)
    note(step, sender, to, paid, None if paid else "the zone sent the money back", expect)


def pay_inside(step, sender, to, expect, amount=SMALL):
    """A payment between two accounts of the zone, sent to the server users get, checked on the operator's port."""
    nonce = int(sure(OPERATOR, "eth_getTransactionCount", address[sender], "latest"), 16)
    raw = cast("mktx", coin, "transfer(address,uint256)", address[to], amount, "--nonce", nonce, "--gas-limit", 2_000_000,
               "--rpc-url", IN_OPERATOR, who=sender)
    before, number = held(to), cast("keccak", raw)
    _, refused = ask(ZONE, "eth_sendRawTransaction", raw, token=passes[sender])
    if refused:
        time.sleep(3)
        receipt = sure(OPERATOR, "eth_getTransactionReceipt", number)
    else:
        receipt = until(lambda: sure(OPERATOR, "eth_getTransactionReceipt", number), "the payment's block", 20)
    paid = bool(receipt) and int(receipt["status"], 16) == 1
    assert held(to) - before == (amount if paid else 0)
    if not paid and not refused:  # the receipt gives no reason, a dry run of the same payment does
        same = {"from": address[sender], "to": coin, "data": f"0xa9059cbb{padded(to)}{amount:064x}"}
        refused = "it failed inside the zone, " + ask(OPERATOR, "eth_call", same, "latest")[1]
    note(step, sender, to, paid, refused, expect)
    return receipt


def block_list(who, blocked):
    """The issuer changes its list on the main chain, and the zone picks it up."""
    send(IN_MAIN, "issuer", POLICIES, "modifyPolicyBlacklist(uint64,address,bool)", policy, address[who], str(blocked).lower())
    until(lambda: cast("call", POLICIES, "isAuthorized(uint64,address)(bool)", policy, address[who],
                       "--rpc-url", IN_OPERATOR) == str(not blocked).lower(), "the zone to see the list", 30)


def main_records(first, last):
    for n in range(first, last + 1):
        for tx in sure(MAIN, "eth_getBlockByNumber", hex(n), True)["transactions"]:
            yield [tx, sure(MAIN, "eth_getTransactionReceipt", tx["hash"])]


def found(answer, needles):
    text = json.dumps(answer).lower()
    return [name for name, needle in needles.items() if needle in text]


def needles_for(amount):
    # Numbers without leading zeros, so they are found however they are packed.
    return {"payer": address["payer"][2:], "receiver": address["receiver"][2:], "amount": f"{amount:x}",
            "payer's balance": f"{held('payer'):x}", "receiver's balance": f"{held('receiver'):x}"}


def who_reads(number, block, needles, readers, expect):
    """Every reader asks the same questions. Each answer is searched for the two accounts, the amount and both balances."""
    table, one_block = {}, {"fromBlock": block, "toBlock": block}
    for reader, (url, asker, holder) in readers.items():
        # The operator's port does not check who asks, so there the balance question can name the owner itself.
        questions = {
            "the payment by its number": ("eth_getTransactionByHash", number),
            "its receipt": ("eth_getTransactionReceipt", number),
            "the block with all its payments": ("eth_getBlockByNumber", block, True),
            # The server users get only answers a search for records that names one account.
            "records of money from the payer": ("eth_getLogs", one_block | {"topics": [None, "0x" + padded("payer")]}),
            "records of money to the receiver": ("eth_getLogs", one_block | {"topics": [None, None, "0x" + padded("receiver")]}),
            "the payer's balance": ("eth_call", balance_question(asker or "payer", "payer"), "latest"),
            "the receiver's balance": ("eth_call", balance_question(asker or "receiver", "receiver"), "latest")}
        answers = {}
        for question, (method, *params) in questions.items():
            answer, refused = ask(url, method, *params, token=passes.get(holder))
            answers[question] = f"refused, {refused}" if refused else found(answer, needles)
        sees = [n for n in needles if any(n in a for a in answers.values() if isinstance(a, list))]
        table[reader] = {"sees": sees, "answers": answers}
        print(reader, "sees", ", ".join(sees) or "none of it")
        assert sees == expect[reader], f"expected {expect[reader]}"
    return table


READERS = {"a visitor with no pass": (ZONE, "other", None), "another user of the zone": (ZONE, "other", "other"),
           "the receiver": (ZONE, "receiver", "receiver"), "the payer": (ZONE, "payer", "payer"),
           "the zone's operator, on its own port": (OPERATOR, None, None)}
ALL = ["payer", "receiver", "amount", "payer's balance", "receiver's balance"]
NOBODY = {"a visitor with no pass": [], "another user of the zone": []}
DEPOSIT = NOBODY | {"the receiver": ["receiver", "amount", "receiver's balance"], "the payer": ["payer's balance"],
                    "the zone's operator, on its own port": ALL}
MEMBERS = NOBODY | {"the receiver": ALL[:3] + ALL[4:], "the payer": ALL[:4], "the zone's operator, on its own port": ALL,
                    "the organisation's admin": ALL}

# Setup. An issuer makes a token with a block list, the zone's admin lets it into the zone, and everyone gets gas money.
salt = "0x" + secrets.token_hex(32)
coin = cast("call", "0x20FC000000000000000000000000000000000000", "getTokenAddress(address,bytes32)(address)",
            address["issuer"], salt, "--rpc-url", IN_MAIN).lower()
cast("tip20-token", "create", "Test dollar", "TEST", "USD", GAS_TOKEN, address["issuer"], salt, "--rpc-url", IN_MAIN, who="issuer")
send(IN_MAIN, "issuer", coin, "grantRole(bytes32,address)", cast("keccak", "ISSUER_ROLE"), address["issuer"])
for who in ("payer", "receiver"):
    send(IN_MAIN, "issuer", coin, "mint(address,uint256)", address[who], MINT)
made = send(IN_MAIN, "issuer", POLICIES, "createPolicy(address,uint8)(uint64)", address["issuer"], 1)
policy = next(int(l["topics"][1], 16) for l in made["logs"] if l["address"].lower() == POLICIES.lower())
send(IN_MAIN, "issuer", coin, "changeTransferPolicyId(uint64)", policy)
send(IN_MAIN, "zone admin", portal, "enableToken(address)", coin)
insiders = ("payer", "receiver", "other", "company admin", "zone admin")
assert not any(pool.map(lambda who: deposit(who, who, GAS_TOKEN, 50_000_000), insiders))
start = {"payer": 5_111_222_333, "receiver": 4_222_333_111}
assert not any(pool.map(lambda who: deposit(who, who, coin, start[who]), start))
until(lambda: all(held(who) == start[who] for who in start), "the first deposits inside the zone")
passes = dict(zip(insiders, pool.map(login, insiders)))
for who in insiders:  # every pass works, so an empty answer later is not a bad pass
    own, refused = ask(ZONE, "eth_call", balance_question(who, who) | {"to": GAS_TOKEN}, "latest", token=passes[who])
    assert not refused and int(own, 16) > 0, (who, refused)

print("\nPart 1, organisations off, as on the main network today")
first = height(MAIN) + 1
pay_by_deposit("a private payment, as a deposit into the receiver's zone account", "payer", "receiver", True, PAY)
needles = needles_for(PAY)
credit = sure(OPERATOR, "eth_getLogs", {"fromBlock": "0x1", "toBlock": "latest", "address": coin,
                                        "topics": [None, None, "0x" + padded("receiver")]})[-1]
today = who_reads(credit["transactionHash"], credit["blockNumber"], needles, READERS, DEPOSIT)
on_main = [found(r, needles) for r in main_records(first, height(MAIN))]
seen_on_main = [n for n in needles if any(n in f for f in on_main)]
print("anyone, on the main chain, sees", ", ".join(seen_on_main))
assert seen_on_main == ["payer", "amount"]

first, purse, tag = height(MAIN) + 1, held("supplier", MAIN), {
    "sender": address["receiver"][2:], "paid": address["supplier"][2:], "amount": f"{OUT:x}"}
cast("tempo", "zone", "withdraw", "--zone-id", zone_id, "--zone-chain-id", chain, "--token", coin, "--amount", OUT,
     "--to", address["supplier"], "--approve", "--rpc-url", IN_ZONE, who="receiver")
until(lambda: held("supplier", MAIN) == purse + OUT, "the withdrawal on the main chain")
withdrawal = sorted({n for r in main_records(first, height(MAIN)) for n in found(r, tag)})
print("a withdrawal to a supplier shows, on the main chain,", ", ".join(withdrawal))
assert withdrawal == ["amount", "paid"]

pay_inside("a payment between two accounts inside the zone", "payer", "receiver", "Unauthorized")
block_list("receiver", True)
pay_by_deposit("the token's issuer blocked the receiver", "payer", "receiver", "sent the money back")
pay_by_deposit("same, a receiver who is not blocked", "payer", "other", True)
block_list("receiver", False)
pay_by_deposit("the issuer took the block away", "payer", "receiver", True)
send(IN_MAIN, "zone admin", portal, "pause()")
pay_by_deposit("the zone's admin paused the zone", "payer", "receiver", "PortalIsPaused")
send(IN_MAIN, "zone admin", portal, "resume()")
pay_by_deposit("the admin ended the pause", "payer", "receiver", True)

print("\nPart 2, organisations on, with the payer and the receiver in the same one")
send(IN_MAIN, "zone admin", portal, "setIdentityConfig(address,bool)", address["zone admin"], "true")
time.sleep(4)
made = send(IN_OPERATOR, "zone admin", IDENTITY, "createOrg(address)", address["company admin"])
org = next(int(l["topics"][1], 16) for l in made["logs"] if l["address"].lower() == IDENTITY)
send(IN_OPERATOR, "company admin", IDENTITY, "addMembers(uint64,address[])", org, f"[{address['payer']},{address['receiver']}]")
pay_inside("before the organisation allowed payments between its members", "payer", "receiver", "OrgPolicyForbids")
send(IN_OPERATOR, "company admin", IDENTITY, "setEdge(uint64,uint64,address[],bool)", org, org, f"[{coin}]", "true")
first = height(MAIN) + 1
receipt = pay_inside("a payment inside the zone, between two members", "payer", "receiver", True, INSIDE)
needles = needles_for(INSIDE)
coming = who_reads(receipt["transactionHash"], receipt["blockNumber"], needles,
                   READERS | {"the organisation's admin": (ZONE, "company admin", "company admin")}, MEMBERS)


def settled():
    tip = cast("call", portal, "blockHash()(bytes32)", "--rpc-url", IN_MAIN)
    head = sure(OPERATOR, "eth_getBlockByHash", tip, False)
    return tip if head and int(head["number"], 16) >= int(receipt["blockNumber"], 16) else None


fingerprint = until(settled, "the batch on the main chain", 60)
records = list(main_records(first, height(MAIN)))
batches = [r for r in records if fingerprint[2:] in json.dumps(r)]
leaked = sorted({n for r in records for n in found(r, needles)})
print(len(records), "records on the main chain since that payment,", ", ".join(leaked) or "none of it in them")
assert batches and not leaked
block_list("payer", True)
pay_inside("the token's issuer blocked the payer", "payer", "receiver", ", PolicyForbids")
block_list("payer", False)
pay_inside("the issuer took the block away", "payer", "receiver", True)

result = {"date": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
          "zone software": sure(OPERATOR, "web3_clientVersion"), "main chain": sure(MAIN, "web3_clientVersion"),
          "organisations off, who reads a deposit into someone else's account": today,
          "organisations off, the main chain shows": seen_on_main,
          "organisations off, a withdrawal shows on the main chain": withdrawal,
          "organisations on, who reads a payment inside the zone": coming,
          "organisations on, records on the main chain since that payment": len(records), "of them settling its block": len(batches),
          "organisations on, the main chain shows": leaked, "steps": steps,
          "a pause lasts at most, seconds": int(cast("call", portal, "PAUSE_DURATION()(uint64)", "--rpc-url", IN_MAIN).split()[0])}
pathlib.Path(sys.argv[1]).write_text(json.dumps(result, indent=1) + "\n", encoding="utf8")
