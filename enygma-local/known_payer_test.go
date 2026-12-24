package tests

// TestPaymentNamesNobody is my own check, kept outside Rayls' code. It shares
// the helpers in key_change_test.go. run.sh copies both in and runs them.
//
// On the testnet no outsider can say who made a payment, so a search there can
// only look for every registered account. Here I know the answer. Six accounts
// pay each other, every pair once in each direction, which makes 30 payments,
// and one account sends them all in, as a relayer would. Does the address or a
// public key of any of the six stand in a payment?
//
// The same search on each registration and each deposit, where they do stand in
// the open, shows that it finds them, both in the call and in the events.

import (
	"bytes"
	"fmt"
	"math/big"
	"slices"
	"testing"

	dvpcore "github.com/raylsnetwork/enygma_dvp/src/core"
	rpcore "github.com/raylsnetwork/enygma_retail_payments/src/core"

	"github.com/ethereum/go-ethereum"
	"github.com/ethereum/go-ethereum/accounts/abi/bind"
	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/core/types"
)

// send runs a contract call and returns its transaction once it is mined.
func (k *keyChange) send(contract *bind.BoundContract, from *bind.TransactOpts, method string, args ...any) common.Hash {
	tx, err := contract.Transact(from, method, args...)
	k.must(method, err)
	receipt, err := bind.WaitMined(k.ctx, k.client, tx)
	k.must(method, err)
	if receipt.Status != types.ReceiptStatusSuccessful {
		k.t.Fatalf("%s failed", method)
	}
	return tx.Hash()
}

// deposit gives an account test tokens, which it puts in the pool from its own
// address. It is Rayls' depositFor, except that there one account pays for all.
func (k *keyChange) deposit(who kcAccount, amount int64) (pwNote, common.Hash) {
	payer := *who.auth
	payer.GasLimit = k.owner.GasLimit // without a limit the local chain runs the deposit many times to estimate one
	value := big.NewInt(amount)
	k.send(k.erc20, k.owner, "mint", payer.From, value)
	k.send(k.erc20, &payer, "approve", k.vaultAddr, value)
	secret, capsule, err := rpcore.Encapsulate(who.view.EncapsKey)
	k.must("deposit secret", err)
	saltBytes, err := rpcore.DerivePaymentSalt(secret)
	k.must("deposit salt", err)
	key, err := rpcore.DerivePaymentKey(secret)
	k.must("deposit key", err)
	salt := rpcore.SaltBToField(saltBytes)
	commit, err := rpcore.Erc20CommitmentV2(who.spend.PublicKey, salt, value, k.tokenId)
	k.must("deposit coin", err)
	sealed, err := rpcore.EncryptPayload(key, k.tokenId, value)
	k.must("deposit data", err)
	tx := k.send(k.vault, &payer, "depositV2", []*big.Int{value, who.spend.PublicKey, salt, k.tokenId}, capsule, sealed)
	return pwNote{spend: who.spend, view: who.view, salt: salt, value: value, commit: commit}, tx
}

// joined finds the transaction in which an account registered.
func (k *keyChange) joined(who kcAccount) common.Hash {
	logs, err := k.client.FilterLogs(k.ctx, ethereum.FilterQuery{Addresses: []common.Address{k.registry},
		Topics: [][]common.Hash{nil, {common.BytesToHash(who.auth.From.Bytes())}}})
	k.must("find the registration", err)
	if len(logs) == 0 {
		k.t.Fatal("the registration left no event")
	}
	return logs[0].TxHash
}

// shown is everything a transaction shows to anyone, in two parts: who sent it
// with what they sent, and every event it left.
func (k *keyChange) shown(hash common.Hash) (call, events []byte) {
	tx, _, err := k.client.TransactionByHash(k.ctx, hash)
	k.must("transaction", err)
	from, err := types.Sender(types.LatestSignerForChainID(tx.ChainId()), tx)
	k.must("sender", err)
	receipt, err := k.client.TransactionReceipt(k.ctx, hash)
	k.must("receipt", err)
	var parts [][]byte
	for _, l := range receipt.Logs {
		for _, topic := range l.Topics {
			parts = append(parts, topic.Bytes())
		}
		parts = append(parts, l.Data)
	}
	return bytes.Join([][]byte{from.Bytes(), tx.Data()}, []byte("|")), bytes.Join(parts, []byte("|"))
}

// named lists which of an account's public data stand in those bytes.
func named(data []byte, who kcAccount) (found []string) {
	if bytes.Contains(data, who.auth.From.Bytes()) {
		found = append(found, "address")
	}
	if bytes.Contains(data, common.BigToHash(who.spend.PublicKey).Bytes()) {
		found = append(found, "spend key")
	}
	for piece := range slices.Chunk(who.view.EncapsKey, 32) { // a view key is long, any 32 bytes of it count
		if bytes.Contains(data, piece) {
			return append(found, "view key")
		}
	}
	return found
}

// mustName stops the test unless the search finds what I expect in each part.
func (k *keyChange) mustName(what string, tx common.Hash, who kcAccount, inCall, inEvents []string) {
	call, events := k.shown(tx)
	if got := named(call, who); !slices.Equal(got, inCall) {
		k.t.Fatalf("the call of the %s names its account by %v, want %v", what, got, inCall)
	}
	if got := named(events, who); !slices.Equal(got, inEvents) {
		k.t.Fatalf("the events of the %s name its account by %v, want %v", what, got, inEvents)
	}
}

func TestPaymentNamesNobody(t *testing.T) {
	all := []string{"address", "spend key", "view key"}
	k := newKeyChange(t)
	auditor := k.auditor()
	k.takeOver(auditor)
	people := make([]kcAccount, 6)
	for i := range people {
		people[i] = k.account()
		k.must("register", k.register(people[i], auditor))
		k.mustName("registration", k.joined(people[i]), people[i], all, all)
	}

	payments := 0
	for i, payer := range people {
		for j, payee := range people {
			if i == j {
				continue
			}
			payments++
			note, deposited := k.deposit(payer, 1000)
			k.mustName("deposit", deposited, payer, all[:2], all[:1])

			p := k.spend(fmt.Sprintf("payment %d (account %d to account %d)", payments, i+1, j+1), note, payee, int64(100+payments))
			notes, err := dvpcore.ScanForErc20Notes(payee.view.DecapsKey, payee.spend.PublicKey, p.events)
			k.must("scan", err)
			if len(notes) != 1 || notes[0].Amount.Int64() != p.amount {
				t.Fatalf("%s: the recipient can't open it", p.label)
			}
			call, events := k.shown(p.tx)
			for n, who := range people {
				if got := append(named(call, who), named(events, who)...); len(got) != 0 {
					t.Fatalf("%s names account %d by its %v", p.label, n+1, got)
				}
			}
		}
	}
	t.Logf("%d registrations: call and events both show the account's address, spend key and view key", len(people))
	t.Logf("%d deposits: the call shows the depositor's address and spend key, the events show the address", payments)
	t.Logf("%d payments: none shows an address, spend key or view key of any of the %d accounts", payments, len(people))
}
