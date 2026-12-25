# Which EVM chains offer confidential transactions for institutions?

Rayls Private Networks, ZKsync Prividium and Besu with Paladin do, on networks that institutions run themselves. On public EVM chains there are Zama on Ethereum, Fhenix on Arbitrum, eERC on Avalanche and Rayls Enygma Public (a testnet pilot). COTI and Oasis Sapphire build private computation into the chain itself.

Hiding the amount does not hide who paid whom. I read one confidential payment on each of five networks. On four of them both wallets were readable and only the amount was encrypted. On the fifth, the Rayls testnet pilot, neither the wallets nor the amount was shown. Its auditor can read them. In the words of [Rayls' docs](https://docs.rayls.com/docs/enygma-public-who-sees-what?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan), "Enygma Public shields payments from the public, not from the auditor". The whole history says the same about the wallets. Both addresses were readable in all 11,274 private transfers of those four tokens. At least one COTI payment had its amount in the open too. The only accounts that appear in the 555 private payments since the Rayls pilot opened are three that run the service.

Someone else can often stop the money too. In simulations and local demos on five tokens, somebody other than the payer could stop a payment on four of them. Local demos of Prividium's permission gate and of a Tempo zone gave the same answer.

**Read the article:** [Which EVM chains offer confidential transactions for institutions?](https://medium.com/@bunnyyxtan/which-evm-chains-offer-confidential-transactions-for-institutions-3b077a34b85e) (Medium, 25 December 2026). A short version is on [Binance Square](https://www.binance.com/en/square/post/402615602739470).

This repository holds the tests behind that answer, with the scripts and the raw output. The public chains were read up to 23 December 2026, and the local demos ran on 23 and 24 December. The five payments are from 18 October to 22 December 2026, and the histories start on the day each token or pool was created. Nothing here needs a wallet, and no script sends a transaction to a public chain. Only `full_history.py` needs a server of your own. The Rayls bank network, the Paladin network, Prividium's permission gate, the Tempo zone and the tests on Rayls' public Enygma code ran on a single local system.

## The nine options

From each project's docs, read on 22 and 23 December 2026. The grouping is mine. The column on stopping a payment comes from the tests and the published functions further down.

| Option | Where it runs | What outsiders can't read | Who else can read it | Who can stop a payment | Stage |
|---|---|---|---|---|---|
| [Rayls Private Networks](https://docs.rayls.com/docs/enygma-privacy-and-auditing?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) | one EVM chain per institution, joined by a shared Hub | payment amounts | the network's operator, every transfer between institutions | the operator can freeze a token (local demo) | Rayls says [in production](https://www.rayls.com/products/enygma-sovereign?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) |
| [ZKsync Prividium](https://docs.prividium.com/getting-started/introduction/data-on-l1) | a permissioned chain that settles to Ethereum | transaction contents and contract state | whoever the operator's admin [gives permission](https://docs.prividium.com/configuring/users/system-permissions) | the administrator, by taking away a rule or a role (local demo of its permission gate) | ZKsync said ["production-ready"](https://www.zksync.io/blog/introducing-zksync-prividium-private-blockchain-infra) in May 2025 |
| [Besu with Paladin](https://github.com/besu-eth/besu-docs/blob/main/docs/private-networks/concepts/privacy-with-paladin.md) | beside a normal Besu node | payment details, they see hashes, state roots or proofs | for Noto tokens, the notary. For the Zeto type tested here, only the two parties | on Noto, the custodian of an approved list and the notary (local demo). On the Zeto type, nobody that I found | [version 1.0.0](https://github.com/LFDT-Paladin/paladin/releases/tag/v1.0.0), 25 June 2026 |
| [Zama](https://docs.zama.org/protocol/tokens/confidential-wrapper) | Ethereum | balances and amounts | an observer, if the token's owner adds one | on cUSDC, the token's owner and Circle (simulated) | mainnet |
| [Fhenix](https://docs.fhenix.io/app/index) | Arbitrum One and Ethereum | balances and amounts | an observer, if the token's owner adds one | on fUSDC, the token's owner (simulated) | mainnet |
| [Avalanche eERC](https://github.com/ava-labs/EncryptedERC/blob/main/README.md) | any EVM chain, tested here on Avalanche | balances and amounts | an auditor, if the token has one | on eUSDC, nobody that I found. The owner can blacklist a token, but that only blocks new deposits | not stated in its docs, one live token found |
| [Rayls Enygma Public](https://docs.rayls.com/docs/enygma-public?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) | Rayls testnet | sender, recipient and amount | the deployment's auditor, every shielded payment | by the docs, no contract there can freeze, pause or block an account's funds. A relayer run by Rayls submits the transactions | testnet pilot since 12 November 2026, test tokens. Mainnet comes after a quantum-secure testnet, [no date given](https://www.rayls.com/blog/rayls-post-quantum-roadmap?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) as of 23 December 2026 |
| [COTI](https://docs.coti.io/coti-documentation/build-on-coti/tools/contracts-library/tokens/private-erc20) | its own Ethereum Layer 2 | balances and amounts | depends on the contract | on p.USDC.e, nobody that I found. The token has no pause or block, and its bridge has both | mainnet |
| [Oasis Sapphire](https://docs.oasis.io/build/sapphire/ethereum) | its own EVM chain | contract state | depends on the contract | depends on the contract | mainnet |

I looked at five more. [Tempo Zones](https://tempo.com/docs/zones.md) (beta) have their own section below. I read the docs of the other four and did not test them. They are [Base Ledgers](https://docs.base.org/get-started/private-transactions.md) (early access), [Arc Privacy Sector](https://docs.arc.io/arc/concepts/opt-in-privacy.md) (developer network), [Privacy Boost](https://www.optimism.io/blog/privacy-comes-to-the-op-stack) on OP Mainnet (live for its customers) and [Polygon private payments with Hinkal](https://www.polygon.technology/blog/private-payments-are-live-on-polygon) (live since May 2026). This is a selection. Canton, Aztec and Midnight are not EVM chains, so they are left out.

Rayls says Enygma Sovereign, the privacy protocol of its private networks, is in production ["with one of the largest clearing houses in the world"](https://www.rayls.com/blog/rayls-enygma-public-testnet-pilot?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan). The clearing house isn't named there. For none of the nine did I find a bank or clearing house saying for itself that it runs the confidential feature in production.

Rayls also says Núclea in Brazil has been [in production on Rayls since June 2024](https://www.rayls.com/products/sovereign?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan). It also says Núclea "was one of the first to run Rayls Enygma" in production ([December 2025](https://www.rayls.com/blog/nuclea-rayls-ama-recap?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan)). I found no statement about Enygma from Núclea itself.

## What a stranger reads in one private payment

| Token | Network | Sender | Receiver | Amount |
|---|---|---|---|---|
| cUSDC (Zama) | Ethereum mainnet | public | public | encrypted |
| fUSDC (Fhenix) | Arbitrum One mainnet | public | public | encrypted |
| eUSDC (Avalanche eERC, issuer unknown) | Avalanche C-Chain mainnet | public | public | encrypted |
| p.USDC.e (COTI) | COTI mainnet | public | public | encrypted |
| Enygma Public | Rayls testnet pilot, test tokens | not shown | not shown | not shown |

On the first four, each transfer record names both wallets, and Fhenix's docs list them as public. The Rayls network fee is public, and the payment is sent by a relayer. `python stranger_view.py mine --replay` reads the same payments again and compares every event with a second source. Rayls' node no longer returns the receipt of its payment, so for that one the comparison is the one saved in `data/` on 23 December.

The public fUSDC balance is a stand-in. In the payment above it went from 7,984.0001 to 7,984.0000 for the payer and from 7,984.0000 to 7,984.0001 for the receiver, on two servers (`stand_in.py`). Fhenix's docs describe the same fixed step. The number goes up one step for each payment in and down one for each payment out, so it hints at how many there were. The 12 holders I read showed between 7,984.0000 and 7,984.0188.

## What the whole history of the four mainnet tokens shows

One payment is thin evidence, so `full_history.py` reads every private transfer, deposit and withdrawal since each token was created, up to 23 December 2026.

| Token | Private transfers | Both addresses readable | Payer and receiver pairs | Pairs seen more than once | Payments up to 30 November | Exact amount follows |
|---|---|---|---|---|---|---|
| cUSDC | 9,642 | 9,642 | 4,586 | 1,380 | 8,337 | 100 |
| fUSDC | 1,401 | 1,401 | 201 | 77 | 1,007 | 5 |
| eUSDC | 53 | 53 | 31 | 6 | 47 | 13 |
| p.USDC.e | 178 | 178 | 163 | 12 | 178 | 0 |
| Total | 11,274 | 11,274 | 4,981 | 1,475 | 9,569 | 118 |

Every private transfer record of these tokens names both sides, so the first two columns match by design.

An exact amount can follow without breaking any encryption. An account can't pay out more than it holds, and deposits and withdrawals are public, so each hidden amount has a smallest and a largest value that fits the records. Say a new account deposits 500 and makes one payment to a second new account, which then withdraws 500. Neither gets anything else. Then the payment was 500. The last column counts payments above zero between two different addresses. It is a lower limit, because the ranges can be wider than they have to be and never narrower.

What backs this up:

- For every token, deposits minus withdrawals equal what the contract holds, to the last unit.
- Every new private coin has a public deposit behind it.
- Of the real public amounts, a tenth were hidden on purpose, 856 in all. The true amount lay inside the range the method gave, every time.
- For cUSDC and fUSDC, the withdrawals the contract reports add up to the USDC it paid out.
- A second set of servers gave the same records. I compared them one by one, and none was missing or different (`data/second-source-2026-12-23T17-00Z.json`). Only fUSDC's public USDC payments have no second copy, and the balance check covers those. The file holds the result, not the comparing script. To check it yourself, run `full_history.py` with other servers and compare the `fingerprint`.

The amounts part ends on 30 November 2026. The script stops when an account's records don't add up, and up to that day they do for all four tokens. It names no account, pair or payment.

## What the whole history of the Enygma Public testnet pilot shows

`testnet_history.py` reads every transaction of the three pools since they were created. A private payment here is a transaction in which every call is a private transfer. There were 642, and 555 of them came after the pilot opened on 12 November 2026.

| Transactions since 12 November that spend a private coin | Read | Name an account in the call | Name an account in the events |
|---|---|---|---|
| private payment | 555 | 0 | 0 |
| private trade | 148 | 0 | 0 |
| deposit, with its fee paid from the pool | 274 | 274 | 274 |
| withdrawal | 437 | 437 | 437 |
| other public action, with its fee paid from the pool | 89 | 89 | 89 |

"Name an account" means that the address, spend key or view key of one of the 608 accounts registered so far stands in the data. The relayer, which sends every transaction in this table, is left out. The last three kinds name an account by design, so they show that the search works in both places. The only addresses in the 555 payments are 7 contracts and the 3 accounts that run the service.

What timing shows among testers. Deposits and withdrawals are public by design, and so are their times.

| | Since 12 November | December only |
|---|---|---|
| private payments | 555 | 196 |
| notes that had gone into the pool before a payment, lowest and median | 98 and 1,360 | 1,659 and 2,215 |
| accounts that had made a deposit by then, lowest and median | 12 and 140 | 136 and 318 |
| payments within 5 minutes of a deposit | 294 (53%) | 69 (35%) |
| the same, with the payment times moved back 1, 2, 3 or 7 days | 9% to 16% | 2% to 10% |
| withdrawals | 437 | 109 |
| went to the account that deposited last | 151 | 44 |
| the same by chance, average of 2,000 shuffles | 5.6 | 6.5 |

Notes are Rayls' word for private coins. A payment's notes can be confused with at most the notes that went into the pool, spent ones included, because the records don't say which ones are spent. Rayls' [protocol notes](https://github.com/raylsnetwork/Enygma/blob/a2f3930b574609e384463b1510ef6755fcc4de03/enygma_retail_payments/protocol_description.md) put the ceiling at 65,535 notes. Notes and accounts are not people, and one tester can have several of both. A withdrawal names its account, so there I could check a guess. For a private payment I had nothing to check it against. These are testers on a testnet, so the table shows how testers behave and says little about real users.

The public fee does not carry the amount. 259 of the 555 payments show one, and each equals a round gas allowance times the gas price times the token rate, plus 15%. All of those are public, and nothing is left over.

## 30 payments where the payer is known

I don't know who made each testnet payment, so the search above looks for every account. `enygma-local/known_payer_test.go` turns that around on a local copy of [Rayls' public Enygma code](https://github.com/raylsnetwork/Enygma/tree/a2f3930b574609e384463b1510ef6755fcc4de03). Six accounts pay each other, every pair once in each direction, and one account sends all 30 payments in. None of them shows the address, spend key or view key of any of the six. The same search finds all three in every registration, in the call and in the events. In every deposit it finds the address in both and the spend key in the call.

## Who can stop a private payment

| Token | Tried | Result |
|---|---|---|
| cUSDC | the token's owner blocks the sender | payment refused |
| cUSDC | Circle's USDC blacklister lists the sender on plain USDC | payment refused |
| cUSDC | Circle lists the cUSDC contract itself | private payments inside still go through |
| cUSDC | the owner names a pauser (none was set on 23 December), who pauses the token | payment refused |
| fUSDC | the owner pauses the token | payment and withdrawal refused |
| fUSDC | the token's owner blocks the payer | payment and withdrawal refused |
| fUSDC | the token's owner blocks the receiver | payment refused |
| cUSDC, fUSDC | someone who is not the owner tries to block | the block is refused and the payment still works |
| Enygma Public (testnet pilot) | from [the docs](https://docs.rayls.com/docs/enygma-public-who-sees-what?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) | no contract there can freeze, pause or block an account's funds, and an upgrade by the owner multisig could change that. A relayer run by Rayls submits the transactions. What a token's issuer could do to tokens held there was not checked |
| eUSDC | nothing to try, I read its 39 published functions | no switch that stops a private payment. The owner can blacklist a token, but that only blocks new deposits |
| p.USDC.e | nothing to try, I read the published functions, 45 in the token and 60 in its bridge | none in the token. The bridge, which takes money in and out, has a blacklist and a pause |
| Rayls Private Network (local demo) | the operator freezes the token for Bank B | Bank A's payment is refused before it leaves, and works again after unfreezing |
| Paladin Noto token (local demo) | the custodian takes Bank B off the approved list | Bank A's payment to Bank B is refused, and works again once Bank B is back on the list. Bank B could still pay Bank A in between |
| Paladin Noto token (local demo) | the notary's Paladin node is switched off | a payment took 1 second before. With the notary off it had not settled after 30 seconds, and it went through once the notary was back |
| Paladin Zeto token (local demo) | the issuer's Paladin node is switched off | the payment goes through |
| Prividium's permission gate (local demo) | the administrator takes the payment rule away | both banks' payments are refused, and work again once the rule is back |
| Prividium's permission gate (local demo) | the administrator takes one bank's role away | that bank's payment is refused, and the other bank's goes through |
| Tempo zone (local demo) | the token's issuer blocks the receiver | the zone sends the money back, and a payment to someone else goes through |
| Tempo zone (local demo) | the zone's operator pauses the zone | the main chain refuses the deposit, and takes it again after the pause |

The cUSDC and fUSDC rows are simulations on top of the newest block (`eth_simulateV1`), so nothing was sent and nobody was blocked. Only the payer can encrypt an amount on fUSDC, so the script runs [a real payment](https://arbiscan.io/tx/0x7a65c090c6387d21f2ac1f60d37ee1119cb695691886a1b89dfc03b3df44a33a) again, with a withdrawal of 0.01 beside it.

Switches like these do get used. Circle blacklisted the cUSDC contract from 30 May 2026 01:08 UTC to 1 June 18:58 UTC, after a [US judge's order](https://www.theblock.co/post/403091/court-ordered-circle-freeze-traps-12-6-million-in-zama-cusdc-contract-amid-overnight-finance-suit) in a lawsuit against someone else. In that time the contract took 0 deposits and paid 0 withdrawals, although three withdrawals were requested. Over the same number of blocks just before, it took 3 deposits and paid 6 withdrawals.

## Who can read the amounts today

| Token | Extra readers on 23 December 2026 | Who decides |
|---|---|---|
| cUSDC | none | the token's owner |
| fUSDC | none active. One grant ran from 12 to 15 December and was revoked | the token's owner |
| eUSDC | one auditor account, set on 25 June 2025 and not changed since | the token's owner |
| p.USDC.e | no auditor function in the token's published interface | not applicable |
| Enygma Public (testnet pilot) | 4 accounts hold the auditors' reading key, 3 more are on the auditor list without it | an existing auditor adds the next, [per the docs](https://docs.rayls.com/docs/enygma-public-who-sees-what?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) |

The owners of cUSDC, fUSDC, eUSDC and the Enygma registry are contracts themselves. The p.USDC.e contract takes an encrypted amount or a plain one, so check which function a wallet calls. In [one](https://mainnet.cotiscan.io/tx/0x9e4ea2e9f86106ae70d862aa857ede2c97b6645103d43c6027b4061b81e0b9db) of its 178 private transfers the payer used the plain function, and anyone can read the 1.991 it moved. The other 177 calls handed the token an encrypted value. That count goes by the function called, and it doesn't show that none of those amounts can be worked out.

## One bank-to-bank payment, seen from the shared Hub and from the supervisor

I ran a three-bank Rayls Private Network on a single system from Rayls' public demo images (listed in `bank-network/run/network.txt`). Bank A paid 4,242.1717 test tokens to a new wallet at Bank B. It was there 16 seconds after I started sending, and not yet at 10 seconds.

I searched the data and events of the shared Hub's transactions for the amount and the receiving wallet, in two plain formats, and found neither. The database of the supervisor, who operates the network, had both. The search covers every Hub block from sending to arrival. The controls passed. The same search finds the issued amount, 90,000.5, on the Hub, which [the docs say](https://docs.rayls.com/docs/enygma-privacy-and-auditing?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) is public, and finds the payment on Bank B's own chain. The docs also say ["The sender is not hidden"](https://docs.rayls.com/docs/evm-privacy?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) there. The run can't check that, because the sending wallet in this demo is also the network's admin account. The files in `bank-network/` record this run and don't set up a network by themselves.

## Two private tokens on Besu with Paladin

I ran Paladin 1.0.0 in its default setup on a single system, with three Besu nodes sharing one ledger and three Paladin nodes. In the Noto test each bank has its own node and the notary runs on Bank A's, so the bank with no part in a payment is Bank C. In the Zeto test the issuer is on the first node, and Banks A and B are on the other two. Noto is its token with a notary and Zeto is its token with zero-knowledge proofs.

| Question | Noto | Zeto (`Zeto_AnonNullifier`) |
|---|---|---|
| Amounts on the shared ledger | not found | not found |
| The banks' wallets on the shared ledger | not found | not found |
| The payment's memo on the shared ledger | not found | not searched |
| What the ledger does show | the notary's address on each payment, and coin IDs that reappear when a coin is spent | an account made for that token by the sender's node, the same one on both of Bank A's payments |
| Who could read a payment | payer, receiver and the notary | payer and receiver |
| A node with no part in the payment | no record of it (Bank C) | no record of it (the issuer) |
| Payment while the notary's or issuer's Paladin node is off | waits | goes through |
| Someone could refuse a payment | yes, the custodian through its approved list | no notary, no freeze or pause function in the token's contract, and in a simulation the issuer could not replace that contract |

"Not found" means not found in plain formats (hex, and digits as text). The same search did find an amount and an address that the script put on the ledger in the open. Zeto's [own docs](https://github.com/LFDT-Paladin/zeto) also list tokens with a trusted auditing authority, which were not tested. The Zeto contract does have functions to lock coins, and they need a proof that only the coin's holder can make. The approved list is Paladin's own bond sample ([InvestorList](https://github.com/LFDT-Paladin/paladin/blob/v1.0.0/solidity/contracts/private/InvestorList.sol)), and it checks only the receiver.

To repeat it you need Docker and about 7 GB of free memory for it. Run `paladin/setup.sh` from an empty folder. It starts the network in one container with full rights on its host (`--privileged`), so use a machine of your own. Then unpack `abis.tar.gz` from the [Paladin 1.0.0 release](https://github.com/LFDT-Paladin/paladin/releases/tag/v1.0.0) and run each script in `paladin/` as `python <script> <abis folder> <output folder>`.

## A payment behind Prividium's permission gate

[Prividium Core](https://github.com/matter-labs/prividium-core) is the public code of the gate in front of a Prividium chain. It checks who is asking and applies the administrator's rules. `prividium-gate/` runs it as a local demo, in front of Matter Labs' public server, with a local stand-in for Ethereum behind that. One bank pays another in a test token, then six readers ask the same seven questions. Every answer is searched for both banks' wallets, the amount and both balances.

| Who asks | What the answers held |
|---|---|
| a visitor without a login | nothing |
| another signed-in bank | nothing |
| the paying bank | the payer, the receiver, the amount and the payer's balance |
| the receiving bank | the payer, the receiver, the amount and the receiver's balance |
| the administrator | both accounts, the amount and both balances |
| the operator's own node, behind the gate | both accounts, the amount and both balances |

These answers follow the administrator's rules. Once the administrator opened the balance rule to every signed-in bank, another bank read both balances. The visitor still got nothing.

The same rules stop a payment. With the payment rule taken away, both banks were refused. With one bank's role taken away, only that bank was refused, and it could still read its old payment. The gate stands in front of the chain's own node, which only the operator should reach. A payment the gate had refused was valid, and it went through when handed to that node.

The chain sent 16 transactions to the stand-in for Ethereum, up to the batch that settles the payment. 5 of them carry that batch's fingerprint. None held a wallet, the amount or a balance in this search. The data blob that came with the payment's batch also came with transactions that don't carry its fingerprint, so its content isn't about this payment.

## A payment through a Tempo zone

[Tempo Zones](https://tempo.com/docs/zones.md) are private chains attached to Tempo, a public EVM chain. They are in beta. Money goes in and out through a contract on the main network that anyone can read, so `tempo_zone.py` reads every deposit and withdrawal of three zones, up to block 55,316,350.

| Zone | Deposits | Withdrawals | Of them failed and went back | First deposit |
|---|---|---|---|---|
| 1 | 60,700 | 61,105 | 9 | 2026-08-24 |
| 2, named in the docs | 54,990 | 50,014 | 67 | 2026-08-26 |
| 3 | 3 | 2 | 0 | 2026-10-08 |

Every deposit shows the payer, the token and the amount, with the receiver and the memo encrypted ([example](https://explore.tempo.xyz/tx/0x5daf14c7e38bf3f9ac5f1ccac180f15612d937fd512282b266d7219b0be1d136)). Every withdrawal shows the receiver, the token and the amount, with a one-time code in place of the payer ([example](https://explore.tempo.xyz/tx/0x900c4d096a3447a4a8c30926db5ffd3ee670b3e3e0da914430e8036c635ac149)). [Tempo's docs](https://tempo.com/docs/zones/privacy.md) say the same. The script's count agrees with each contract's own count, and the tokens each contract holds match what went in and out. These totals say nothing about who uses a zone or for what.

The server of zone 2 refuses questions without a key, so `tempo-local/` runs Tempo's own zone software as a local demo. Today balances in a zone [move only by deposit and withdrawal](https://tempo.com/docs/protocol/upgrades/network-upgrades.md), so the first payment is a deposit into the receiver's account. The second goes from one account to another. That needs organisations, which [come with the T15 upgrade](https://tempo.com/docs/zones/concepts/organizations.md), [planned for 12 January 2027](https://tempo.com/docs/protocol/upgrades/network-upgrades.md).

| Who asks | Payment by deposit, as today | Payment between two accounts, with T15 |
|---|---|---|
| a visitor without a pass | nothing | nothing |
| another user of the zone | nothing | nothing |
| the payer | the payer's balance | the payer, the receiver, the amount and the payer's balance |
| the receiver | the receiver, the amount and the receiver's balance | the payer, the receiver, the amount and the receiver's balance |
| the zone's operator | both accounts, the amount and both balances | both accounts, the amount and both balances |
| the organisation's admin | not there yet | both accounts, the amount and both balances |
| anyone, on the main chain | the payer and the amount | nothing |

On the main chain, a withdrawal to a supplier showed the supplier and the amount, without the account that sent it.

Two others can stop a payment. With the receiver on the token issuer's block list, the zone sent the money back. With the zone paused by its operator, the main chain refused the deposit. [Tempo's docs](https://tempo.com/docs/zones/concepts/operator.md) list both, and say a pause ends after 30 days at the latest.

## If the auditor or its key changes

Who can still read the old payments? `new_reader.py` tries a change of reader on top of the deployed contracts. These are dry runs, so nothing is sent and no amount is decrypted.

| Token | Tried | Result |
|---|---|---|
| cUSDC | the owner adds a reader | Zama's access contract would let it open a payment from 30 December 2025 and one from 22 December 2026 |
| cUSDC | the owner removes the reader | no to both |
| fUSDC | the owner grants one payment | that payment only |
| fUSDC | the owner grants one account | a payment by that account, and not an older one between two others |
| fUSDC | the owner grants everything for 30 days | a payment from 21 October 2026 and one from 22 December 2026 |
| fUSDC | the reader stretches a grant to more payments, or to a later end date | refused |
| fUSDC | the owner revokes the grant, or its end date passes | no to both |
| eUSDC | a real payment runs again with another account's key in the auditor's place | refused, the proof no longer fits |
| Enygma Public (testnet pilot) | an auditor adds a new one and gives it a placeholder instead of the reading key | it becomes an auditor, and the first one stays one |
| Enygma Public (testnet pilot) | either auditor, or the owner, replaces the reading key | refused |
| all four | someone without the right makes the change | refused |

- **cUSDC and fUSDC.** The question goes to the network's own access contract, which decides who may open an encrypted amount. It said no to a made-up amount and to any other account. On fUSDC a small contract that accepts any signature stands in for the new reader's own. Taking a reader away stops new requests, and whatever it has already opened stays known.
- **eUSDC.** The same payment goes through when the auditor's own key is written in again, so the refusal comes from the other key. All 53 private payments name the same auditor. My reading is that a new one could open only the payments made after it came in, but there was no change to check that on.
- **Enygma Public.** Rayls' docs say ["The deployment's auditors share that key"](https://docs.rayls.com/docs/enygma-public-who-sees-what?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan). I don't have it, which is why the new auditor got a placeholder. The run shows who the registry accepts as an auditor, not a payment being read. [Its published code](https://testnet-explorer.rayls.com/address/0x2b42b07DB605Aea29Ef2768D249cE8d17c4267F4?tab=contract&utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan) says "a new auditor key means a new registry", and I found no function in it that takes an auditor off the list. The owner can still upgrade the contract. On this testnet the auditor list last changed on 10 November 2026, and the key is the one the registry was created with.

### Reading with keys of my own, on a local copy

To read payments I needed an auditor's keys, so I ran [Rayls' public Enygma code](https://github.com/raylsnetwork/Enygma/tree/a2f3930b574609e384463b1510ef6755fcc4de03) on a local system, three times with fresh accounts and keys. It is not the testnet. That registry works differently, without an approval step or a signing key for auditors. In short, on the local copy a new reading key covers the accounts that join after it, and existing accounts can move to a new registry, with the old auditor's help or by registering again.

An auditor in this code has a signing key that approves new accounts and a reading key that opens the stored copy of each account's view key. The registry stores only the signing key's address, so I changed the reading key by having new accounts encrypt to a new one.

| Payment | Old reading key | New reading key |
|---|---|---|
| to an account that joined before any change | reads it | can't |
| to an account that joined after the signing key changed and the reading key was passed on | reads it | can't |
| to the first account again, after both keys changed | reads it | can't |
| to an account that joined after both keys changed | can't | reads it |

- When only the signing key changed and the reading key was passed on, the new auditor read the payment from before the change and the one after it.
- The registry refused approvals signed by a replaced auditor, both times it was tried.
- An existing account could not move to the new reading key inside the registry. It refused a second registration, the same spend key from another address, and an import by the owner. Rayls' auditor code also refused to approve the account for the new auditor, because the new key can't open the stored copy.
- Rayls' [protocol notes](https://github.com/raylsnetwork/Enygma/blob/a2f3930b574609e384463b1510ef6755fcc4de03/enygma_retail_payments/protocol_description.md) cover both points. They name an account "attested by another signer (an earlier auditor's)" as one an auditor may not be able to read, and they say "The registry checks a signature, not the ciphertexts". So the test also signed an approval by hand with the new auditor's key, skipping Rayls' auditor code. The registry took it, the stored copy stayed the same, and the new key still could not read that account's payments. Rayls' auditor code makes that check before it signs, which is why the test had to go around it.
- The old auditor could pass on an account's view key outside the registry. With it, the new auditor read that account's payments from before and after the change.
- The registry names the auditor that last approved an account, so that can be looked up for each one.

#### Moving every account to a new registry

Rayls' protocol notes also describe "Moving from an earlier registry". The owner copies the accounts into a new registry, and the new auditor checks and approves each one. I tried three ways to do that on the local copy, three times each with fresh accounts and keys (`enygma-local/registry_move_test.go`). The new auditor has a new signing key and a new reading key.

| How the account moved | New auditor reads payments from before the move | New auditor reads payments after it | Old auditor reads payments after it |
|---|---|---|---|
| copied unchanged | no | no | yes |
| copied after the old auditor encrypted its view key again for the new one | yes | yes | yes |
| registered itself again, with a new view key | no | yes | no |

- In the first case the new auditor can't open the copy, and Rayls' auditor code refuses to approve it. The notes say so too, "An import the auditor cannot read stays unattested".
- In the last case the payer has to look up the new key. A payment made with the key from the old registry was still readable to the old auditor and not to the new one.
- The new registry refused an approval made for another registry, a second import of the same account, an import by someone who isn't the owner, and any import after the owner closed it.

To repeat these tests on Linux, follow the notes at the top of `enygma-local/run.sh`. The logs leave out the prover's raw proofs and nothing else.

## Named institutions

On 23 and 24 December 2026 I searched the web for a bank or clearing house that says it runs the confidential feature of one of the nine in production. These were the eight searches.

- bank pilot Zama confidential token production 2026 named bank
- Fhenix confidential stablecoin bank pilot institution December 2026
- Avalanche eERC encrypted ERC AvaCloud bank pilot production 2026
- COTI confidential token bank pilot production 2026 named bank
- Núclea Rayls production receivables Enygma privacy 2026
- Prividium bank live production Deutsche Bank Bundesbank Cari Memento December 2026
- Paladin LFDT Besu private token bank live production 2026 Noto Zeto Kaleido named bank
- Oasis Sapphire confidential payments bank live production 2026 named bank institution

I found none that says so itself. Rayls does say it for Enygma Sovereign, the privacy protocol of its private networks, "in production with one of the largest clearing houses in the world" ([Rayls blog](https://www.rayls.com/blog/rayls-enygma-public-testnet-pilot?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan)), without naming it there.

Rayls also says Núclea "was one of the first to run Rayls Enygma" in production ([Rayls blog](https://www.rayls.com/blog/nuclea-rayls-ama-recap?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan)).

The largest real-money test I found is Project Agorá. The BIS says 28 financial institutions and central banks [completed real payments worth about CHF 800,000](https://www.bis.org/about/bisih/topics/fmis/agora.htm) in a controlled test in July 2026. It [uses Paladin](https://www.suerf.org/publications/suerf-policy-notes-and-briefs/privacy-in-wholesale-cross-border-payments-assessing-project-agora/), and the researchers who assessed its privacy say that test "was not designed to test the privacy properties" they discuss. They also write that "Confidentiality should extend beyond transaction contents". Paladin's own [2026 review](https://lf-decentralized-trust.github.io/governance/project-updates/2026/2026-annual-paladin/) says "Over time we hope to have specific public use-cases to include in the adopters file".

Deutsche Bank's chain on Prividium technology was [reported live](https://cryptobriefing.com/deutsche-bank-zksync-settlement-infrastructure/) in June 2026, and I found no notice from the bank itself. Eight searches can miss things, so this doesn't prove that none exists.

## Files

| File | What it does |
|---|---|
| `stranger_view.py` | one payment per network, every event compared across two sources (for Sapphire only the caller) |
| `full_history.py` | every private transfer, deposit and withdrawal of the four mainnet tokens, and which hidden amounts follow from them |
| `coti_amounts.py` | which COTI payments were sent with a plain amount, going by the function called. Run it after `full_history.py` |
| `testnet_history.py` | every transaction of the pools of the Enygma Public testnet pilot, with the search for accounts, the timing and the fees |
| `stand_in.py` | whether the public fUSDC balance gives the amount away |
| `who_can_stop.py` | the block, blacklist and pause simulations, and the real events |
| `readers_live.py` | who can read each token now |
| `new_reader.py` | what a new reader could open, and who could replace the auditor's key, as dry runs on the deployed contracts |
| `bank-network/` | the local three-bank Rayls run, its scripts and output |
| `paladin/` | the local Paladin network. `who_reads.py`, `who_refuses.py` and `notary_off.py` test the Noto token, `zeto_reads.py` the Zeto token, with the output of each beside it |
| `prividium-gate/` | Prividium's permission gate as a local demo. `setup.sh` starts it, `gate.mjs` asks the questions, `gate.json` is the output |
| `tempo_zone.py` | every deposit into and withdrawal from three Tempo zones, and which fields anyone can read |
| `tempo-local/` | a Tempo zone as a local demo. `setup.sh` starts it, `zone.py` asks the questions, `zone.json` is the output |
| `enygma-local/` | three tests on a local copy of Rayls' public Enygma code, each with its output beside it. `key_change_test.go` changes the auditor's keys, `registry_move_test.go` moves accounts to a new registry, `known_payer_test.go` searches 30 payments for the people in them |
| `keccak.py`, `pinned.json`, `pinned_wallets.json` | the hash function, the payments that `--replay` reads and the wallets of the stop test |
| `data/` | raw output of the runs above |

Python 3.11 or newer, no packages to install. For the public-chain scripts, copy `data/` to a new folder such as `mine/` and run `python <script> mine` from this folder, so the saved results stay as they are. Run `stranger_view.py` with `--replay`, or it picks newer payments. The two history scripts take longer and keep their downloads in `cache/`, so a run that stops can go on where it was. `full_history.py` needs a server of your own for Ethereum, Arbitrum and Avalanche, as the notes at its top explain. I used Alchemy. `new_reader.py` compares a public server with your own if the same variables are set.

## Limits

- The history scripts show what those transfers exposed, up to the block named in each output. They do not prove privacy, and they do not measure use.
- Rayls Enygma Public is a testnet pilot with one relayer and test tokens.
- The bank network is a local demo with three banks and development keys. It says nothing about speed in production.
- "Not found" on the Hub means not found in two plain formats.
- The Paladin network is a local demo too, with test keys. The results cover the two token types and the one sample rule named above.
- The tests in `enygma-local/` cover one version of that code on a local chain. They do not show how the testnet is set up or how Rayls hands keys over. For what the pilot's auditor key opens, check [docs.rayls.com](https://docs.rayls.com/docs/enygma-public-who-sees-what?utm_source=github&utm_medium=community&utm_campaign=the_rail&utm_content=bunnyyxtan).
- `new_reader.py` shows what the contracts would have allowed on 23 December 2026. Nobody made these changes, and the owners of cUSDC, fUSDC and the Enygma registry can upgrade those contracts.
- The timing results show patterns, not who paid. Someone with more data than the public records could learn more.
- The Prividium demo covers its permission gate, with the settings of Matter Labs' public local kit and rules I set. A bank's own installation can have other rules.
- The Tempo zone demo runs a development build of the zone software (0.6.0-dev) and a local main chain, both with the T15 rules. So it is not the version the main network runs today. The first half keeps organisations off, and the zone then refuses payments between two accounts, which is how Tempo's docs describe zones before T15.
- On Oasis Sapphire I read one encrypted call, not a payment.
- Sanctions screening and the travel rule were not looked at.
- Both Rayls sources are run by Rayls, and both COTI sources by COTI.
