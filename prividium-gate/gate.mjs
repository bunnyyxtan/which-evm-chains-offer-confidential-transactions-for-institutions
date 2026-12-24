// Behind Prividium's public permission gate, who can read a payment and who can stop one?
//
// A local demo. The gate is Prividium Core. Behind it runs Matter Labs' public ZKsync OS server with the settings of
// their public local kit, and that chain posts its batches to a local Ethereum stand-in. setup.sh starts all of it.
//
// node gate.mjs <kit folder> <output file>
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire('/app/apps/permissions-api/package.json');
const viem = require('viem');
const { mnemonicToAccount } = require('viem/accounts');

const [kit, out] = process.argv.slice(2);
const GATE = 'http://localhost:8000', NODE = 'http://zksyncos:3050', ETHEREUM = 'http://l1:5010';
const ABI = viem.parseAbi([
    'function transfer(address to, uint256 amount) returns (bool)',
    'function balanceOf(address account) view returns (uint256)',
    'event Transfer(address indexed from, address indexed to, uint256 value)'
]);
const FUND = { payer: 5_111_222_333_444_555_666n, receiver: 1_222_333_444_555_666_777n };
const PAY = 987_654_321_123_456_789n, SMALL = 1_000n;
const USER = { id: 'role-user', roleName: 'user' };

// Test accounts from the public phrase that local Ethereum tools ship with. The gate's sample settings make number 9 its
// administrator. The banks get new accounts on every run, so the script can run again on the same demo.
const wallet = (i) => mnemonicToAccount('test test test test test test test test test test test junk', { addressIndex: i });
const run = 1000 + 10 * Math.floor(Math.random() * 1e6);
const people = {
    admin: wallet(9), issuer: wallet(run), payer: wallet(run + 1), receiver: wallet(run + 2), other: wallet(run + 3)
};
const address = (who) => people[who].address.toLowerCase();
const session = {}, user = {};
let token;

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
async function until(check, what, seconds) {
    for (const end = Date.now() + seconds * 1000; Date.now() < end; await sleep(500)) {
        const got = await check();
        if (got) return got;
    }
    throw new Error(`waited ${seconds} s for ${what}`);
}

async function http(method, url, body, who) {
    const headers = {};
    if (body) headers['content-type'] = 'application/json';
    if (session[who]) headers.authorization = `Bearer ${session[who]}`;
    const reply = await fetch(url, { method, headers, body: body && JSON.stringify(body) });
    const text = await reply.text();
    try {
        return { status: reply.status, json: JSON.parse(text) };
    } catch {
        return { status: reply.status, json: text };
    }
}

// One question to a chain, through the gate or straight to a node. An answer without a result counts as refused.
async function ask(url, method, params, who) {
    const { status, json } = await http('POST', url, { jsonrpc: '2.0', id: 1, method, params }, who);
    if (Object(json).result !== undefined) return { result: json.result };
    return { refused: json?.error?.message ?? json?.message ?? JSON.stringify(json), status };
}
async function sure(url, method, ...params) {
    const reply = await ask(url, method, params);
    assert(!reply.refused, `${method}: ${reply.refused}`);
    return reply.result;
}
const node = (...question) => sure(NODE, ...question);

async function admin(method, path, body) {
    const { status, json } = await http(method, `${GATE}/api${path}`, body, 'admin');
    assert(status < 300, `${method} ${path} gave ${status} ${JSON.stringify(json)}`);
    return json;
}

async function login(who) {
    const hello = await http('POST', `${GATE}/api/siwe-messages`, { address: people[who].address, domain: 'localhost:3000' });
    const { msg, nonceToken } = hello.json;
    assert(msg, JSON.stringify(hello.json));
    const signature = await people[who].signMessage({ message: msg });
    const { json } = await http('POST', `${GATE}/api/auth/login/crypto-native`, { message: msg, signature, nonceToken });
    assert(json.token, JSON.stringify(json));
    session[who] = json.token;
}

async function signed(who, to, data) {
    const nonce = Number(await node('eth_getTransactionCount', address(who), 'latest'));
    return people[who].signTransaction({
        type: 'eip1559', chainId: 506, nonce, to, data,
        gas: to ? 1_000_000n : 10_000_000n, maxFeePerGas: 0n, maxPriorityFeePerGas: 0n
    });
}
async function mined(hash) {
    const receipt = await until(() => node('eth_getTransactionReceipt', hash), hash, 30);
    assert.equal(receipt.status, '0x1', `${hash} failed on the chain`);
    return receipt;
}
const call = (functionName, ...args) => viem.encodeFunctionData({ abi: ABI, functionName, args });
const held = async (who) => BigInt(await node('eth_call', { to: token, data: call('balanceOf', address(who)) }, 'latest'));

// Sends a payment through the gate and checks on the chain itself that the money moved, or that nothing did.
const steps = [];
async function pay(step, from, to, amount = SMALL) {
    const raw = await signed(from, token, call('transfer', address(to), amount)), hash = viem.keccak256(raw);
    const before = [await held(from), await held(to)];
    const reply = await ask(`${GATE}/rpc`, 'eth_sendRawTransaction', [raw], from);
    if (reply.refused) await sleep(3000);
    const receipt = reply.refused ? await node('eth_getTransactionReceipt', hash) : await mined(hash);
    const moved = receipt ? amount : 0n;
    assert.deepEqual([await held(from), await held(to)], [before[0] - moved, before[1] + moved]);
    steps.push({ step, from, to, 'went through': Boolean(receipt), 'reason given': reply.refused ?? null });
    console.log(JSON.stringify(steps.at(-1)));
    return { raw, hash, receipt };
}

// Setup, done straight on the node: a plain token, with money for two banks
const bytecode = readFileSync(`${kit}/dev/interop-setup/scripts/lib/test-token.ts`, 'utf8').match(/'(0x[0-9a-f]+)'/)[1];
const deploy = await signed('issuer', undefined, viem.concat([bytecode, viem.pad(viem.toHex(10n ** 24n))]));
token = (await mined(await node('eth_sendRawTransaction', deploy))).contractAddress.toLowerCase();
for (const who of ['payer', 'receiver']) {
    await mined(await node('eth_sendRawTransaction', await signed('issuer', token, call('transfer', address(who), FUND[who]))));
}

// The administrator adds three banks and registers the token. No rules yet.
await login('admin');
for (const who of ['payer', 'receiver', 'other']) {
    user[who] = await admin('POST', '/users', {
        displayName: who, source: 'crypto_native', roles: [USER.id], wallets: [people[who].address]
    });
    await login(who);
}
await admin('POST', '/contracts', {
    contractAddress: token, abi: JSON.stringify(ABI), name: 'Test token', description: null,
    disclosedAddresses: [], disclosureStartBlock: '0x0'
});
await pay('before the administrator allowed payments', 'payer', 'receiver');

// The rules: every bank may pay, may read its own balance, and may read the records of payments it is part of
const allow = (fn, accessType, extra) => admin('POST', '/contract-permissions', {
    contractAddress: token, functionSignature: `function ${fn}`, methodSelector: viem.toFunctionSelector(fn),
    accessType, isUmbrella: false, ...extra
});
const allowPayments = () => allow('transfer(address,uint256)', 'write', { ruleType: 'checkRole', roles: [USER] });
let paymentRule = await allowPayments();
const balanceRule = await allow('balanceOf(address)', 'read', { ruleType: 'restrictArgument', argumentRestrictions: [{ argumentIndex: 0 }] });
for (const side of ['topic1ConditionType', 'topic2ConditionType']) {
    await admin('POST', '/event-permissions', {
        contractAddress: token, topic0Constant: viem.toEventSelector(ABI[2]), topic1Constant: null, topic2Constant: null,
        topic3Constant: null, topic1ConditionType: null, topic2ConditionType: null, topic3ConditionType: null,
        [side]: 'userAddress', roles: [USER]
    });
}

const ethereumBefore = Number(await sure(ETHEREUM, 'eth_blockNumber'));
const payment = await pay('payments allowed', 'payer', 'receiver', PAY);
const block = payment.receipt.blockNumber;

// Who can read it? Every answer is searched for the two wallets, the amount and both new balances.
const needles = {
    payer: address('payer').slice(2), receiver: address('receiver').slice(2), amount: PAY.toString(16),
    "payer's balance": (await held('payer')).toString(16), "receiver's balance": (await held('receiver')).toString(16)
};
const found = (answer, list = needles) =>
    Object.keys(list).filter((name) => JSON.stringify(answer ?? null).toLowerCase().includes(list[name]));
const questions = (who) => {
    const from = who && { from: address(who) };
    return {
        'the payment by its number': ['eth_getTransactionByHash', [payment.hash]],
        'its receipt': ['eth_getTransactionReceipt', [payment.hash]],
        'the block with all its payments': ['eth_getBlockByNumber', [block, true]],
        "the block's receipts": ['eth_getBlockReceipts', [block]],
        "the token's records": ['eth_getLogs', [{ fromBlock: block, toBlock: block, address: token }]],
        "the payer's token balance": ['eth_call', [{ ...from, to: token, data: call('balanceOf', address('payer')) }, 'latest']],
        "the receiver's token balance": ['eth_call', [{ ...from, to: token, data: call('balanceOf', address('receiver')) }, 'latest']]
    };
};
const readers = {
    'a visitor with no login': [`${GATE}/rpc`], 'another bank': [`${GATE}/rpc`, 'other'],
    'the receiving bank': [`${GATE}/rpc`, 'receiver'], 'the paying bank': [`${GATE}/rpc`, 'payer'],
    'the administrator': [`${GATE}/rpc`, 'admin'], "the operator's own node, without the gate": [NODE]
};
const reads = {};
async function read(reader, label = reader) {
    const [url, who] = readers[reader], answers = {};
    for (const [question, [method, params]] of Object.entries(questions(who))) {
        const reply = await ask(url, method, params, who);
        answers[question] = reply.refused ? `refused, ${reply.refused}` : found(reply.result);
    }
    const seen = Object.keys(needles).filter((name) => Object.values(answers).some((a) => Array.isArray(a) && a.includes(name)));
    reads[label] = { sees: seen, answers };
    console.log(label, 'sees', seen.join(', ') || 'none of it');
}
for (const reader of Object.keys(readers)) await read(reader);

// The administrator's rules decide this. With the balance rule opened to every signed-in bank, another bank asks again.
await admin('DELETE', `/contract-permissions/${balanceRule.id}`);
await allow('balanceOf(address)', 'read', { ruleType: 'public' });
await read('a visitor with no login', 'a visitor, after the balance rule was opened');
await read('another bank', 'another bank, after the balance rule was opened');

const all = Object.keys(needles), parties = all.slice(0, 3), balances = all.slice(3);
assert.deepEqual(Object.values(reads).map((r) => r.sees), [
    [], [], [...parties, "receiver's balance"], [...parties, "payer's balance"], all, all, [], balances
]);

// Who can stop a payment?
await admin('DELETE', `/contract-permissions/${paymentRule.id}`);
await pay('the administrator took the payment rule away', 'payer', 'receiver');
await pay('same, the other bank tries', 'receiver', 'payer');
paymentRule = await allowPayments();
await pay('the rule is back', 'payer', 'receiver');

const setRoles = (roles) => admin('PUT', `/users/${user.payer.id}`, {
    displayName: 'payer', roles, wallets: [people.payer.address]
});
await setRoles([]);
const stopped = await pay("the administrator took one bank's role away", 'payer', 'receiver');
await pay('same, the other bank tries', 'receiver', 'payer');
const stillReads = found((await ask(`${GATE}/rpc`, 'eth_getTransactionByHash', [payment.hash], 'payer')).result);
assert.deepEqual(stillReads, ['payer', 'receiver', 'amount']);

// Control: the refused payment was valid. Handed straight to the node, which only its operator should reach, it passes.
await mined(await node('eth_sendRawTransaction', stopped.raw));
console.log('control, the stopped payment was valid and passed on the node itself');
await setRoles([USER.id]);
await pay('the role is back', 'payer', 'receiver');
const NO = 'Forbidden', YES = null;
assert.deepEqual(steps.map((s) => s['reason given']), [NO, YES, NO, NO, YES, NO, YES, YES]);
assert.deepEqual(steps.map((s) => s['went through']), steps.map((s) => s['reason given'] === YES));

// What reached the Ethereum stand-in, from the payment to the block that settled its batch
const batch = await until(
    async () => (await ask(NODE, 'unstable_getBatchByBlockNumber', [Number(block)])).result, 'the batch on Ethereum', 300);
const secrets = { ...needles, 'payment number': payment.hash.slice(2) };

// A blob holds 31 bytes of data in every 32, so a wallet or an amount in it can have a gap. This takes the gaps out.
const unpacked = (blob) => blob.slice(2).replace(/../g, (byte, at) => (at % 64 ? byte : ''));
const sample = `0x${('11'.repeat(20) + needles.payer).replace(/.{1,62}/g, '00$&')}`;
assert.deepEqual([found(sample, secrets), found(unpacked(sample), secrets)], [[], ['payer']]); // it would be found now

const posted = [];
for (let n = ethereumBefore; n <= batch.execute_sl_block_number; n++) {
    const { transactions } = await sure(ETHEREUM, 'eth_getBlockByNumber', viem.toHex(n), true);
    for (const tx of transactions) {
        const receipt = await sure(ETHEREUM, 'eth_getTransactionReceipt', tx.hash);
        const blobs = tx.blobVersionedHashes ? await sure(ETHEREUM, 'anvil_getBlobsByTransactionHash', tx.hash) : [];
        assert.equal(blobs?.length, tx.blobVersionedHashes?.length ?? 0, 'a blob is missing');
        posted.push({
            hash: tx.hash, 'input bytes': (tx.input.length - 2) / 2, blobs: tx.blobVersionedHashes ?? [],
            'holds the batch fingerprint': JSON.stringify([tx, receipt]).includes(batch.batch_info.state_commitment.slice(2)),
            holds: found([tx, receipt, blobs, blobs.map(unpacked)], secrets)
        });
    }
}
console.log(`${posted.length} records on the Ethereum stand-in,`, posted.flatMap((p) => p.holds).join(', ') || 'none of it in them');
assert(posted.some((p) => p['holds the batch fingerprint']));
assert.deepEqual(posted.flatMap((p) => p.holds), []);

writeFileSync(out, `${JSON.stringify({
    date: new Date().toISOString(), chain: Number(await node('eth_chainId')), node: await node('web3_clientVersion'),
    payment: payment.hash, reads, steps, 'the stopped bank still reads its old payment': stillReads,
    batch, 'posted to the Ethereum stand-in': posted
}, null, 1)}\n`);
