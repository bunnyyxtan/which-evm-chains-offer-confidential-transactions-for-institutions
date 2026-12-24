package tests

// TestAuditorKeyChange is my own check, kept outside Rayls' code. It calls only
// their exported functions and test helpers. run.sh copies it in and runs it.
//
// If the auditor's key changes, who can still read the old payments, and who
// can read the new ones?
//
// In this code an auditor holds two keys.
//   - The signing key approves new accounts. The registry stores its address,
//     and the registry's owner can replace it (setAuditorSigner).
//   - The reading key (ML-KEM-768) opens the copy of each account's view key.
//     That copy is encrypted once, when the account registers. The registry
//     never stores the reading key, so a new one is simulated here by having
//     new accounts encrypt to it.
//
// Auditor A starts. Auditor B has a new signing key and was handed A's reading
// key. Auditor C has a new signing key and a new reading key. Every run makes
// fresh accounts and keys, and reads every copy and payment back from the chain.

import (
	"bytes"
	"crypto/mlkem"
	"errors"
	"fmt"
	"math/big"
	"sort"
	"strings"
	"testing"

	dvpcore "github.com/raylsnetwork/enygma_dvp/src/core"
	rpcore "github.com/raylsnetwork/enygma_retail_payments/src/core"

	"github.com/ethereum/go-ethereum/accounts/abi"
	"github.com/ethereum/go-ethereum/accounts/abi/bind"
	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/core/types"
	"github.com/ethereum/go-ethereum/crypto"
)

// keyChange is one run: Rayls' local test setup plus the registry.
type keyChange struct {
	*pwEnv
	t           *testing.T
	registry    common.Address
	registryABI abi.ABI
}

// kcAccount is a wallet with fresh keys.
type kcAccount struct {
	auth  *bind.TransactOpts
	spend *rpcore.SpendKeyPair
	view  *rpcore.ViewKeyPair
}

// kcPayment is one private payment, with the data the chain holds about it.
type kcPayment struct {
	label  string
	to     common.Address
	amount int64
	tx     common.Hash
	events []dvpcore.OnChainErc20Event
}

// newKeyChange connects to the local chain, the prover and the registry that
// Rayls' setup deployed. The tests in this folder share it.
func newKeyChange(t *testing.T) *keyChange {
	if !chainAvailable() || !serverAvailable("localhost:8082") {
		t.Fatal("needs the local chain and the prover, see run.sh")
	}
	return &keyChange{pwEnv: newPartialWithdrawEnv(t), t: t,
		registry:    common.HexToAddress(loadOnchainReceipts(t)["UserRegistry"].ContractAddress),
		registryABI: loadOnchainABIFile(t, userRegistryArtifact)}
}

func (k *keyChange) must(what string, err error) {
	k.t.Helper()
	if err != nil {
		k.t.Fatalf("%s: %v", what, err)
	}
}

func (k *keyChange) auditor() *rpcore.AuditorKeyPair {
	a, err := rpcore.NewAuditorKeyPair()
	k.must("auditor keys", err)
	return a
}

// account makes a funded wallet. It is not registered yet.
func (k *keyChange) account() kcAccount {
	key, err := crypto.GenerateKey()
	k.must("account key", err)
	auth, err := bind.NewKeyedTransactorWithChainID(key, big.NewInt(hardhatChainID))
	k.must("account", err)
	fundAccount(k.t, k.ctx, k.client, auth.From)
	spend, err := rpcore.NewSpendKeyPair()
	k.must("spend key", err)
	view, err := rpcore.NewViewKeyPair()
	k.must("view key", err)
	return kcAccount{auth, spend, view}
}

// takeOver makes a the registry's signer and checks that the registry says so.
func (k *keyChange) takeOver(a *rpcore.AuditorKeyPair) {
	k.must("setAuditorSigner", rpcore.SetAuditorSigner(k.client, k.owner, k.registry, a.Signer))
	now, err := rpcore.AuditorSigner(k.client, k.registry)
	k.must("auditorSigner", err)
	if now != a.Signer {
		k.t.Fatalf("the registry's signer is %s, want %s", now, a.Signer)
	}
}

// approve has auditor a open an encrypted view key and sign the registration.
func (k *keyChange) approve(a *rpcore.AuditorKeyPair, u kcAccount, kem, aes []byte) ([]byte, error) {
	return rpcore.AttestEscrow(a, big.NewInt(hardhatChainID), k.registry, u.auth.From, u.spend.PublicKey, u.view.EncapsKey, kem, aes)
}

// register encrypts u's view key to a's reading key, gets a's approval and
// sends the registration. It returns the registry's answer.
func (k *keyChange) register(u kcAccount, a *rpcore.AuditorKeyPair) error {
	kem, aes, err := rpcore.EncryptViewKeyForAuditor(a.EncapsKey, u.view.DecapsKey)
	k.must("encrypt the view key", err)
	sig, err := k.approve(a, u, kem, aes)
	k.must("approval", err)
	return rpcore.Register(k.client, u.auth, k.registry, u.spend.PublicKey, u.view.EncapsKey, kem, aes, sig)
}

// refused checks that the registry turned a call down with the named error.
func (k *keyChange) refused(what, want string, err error) {
	k.t.Helper()
	id := k.registryABI.Errors[want].ID
	if !revertedWith(err, id[:4]) {
		k.t.Fatalf("%s: want %s, got %v", what, want, err)
	}
	k.t.Logf("   %s: refused, %s", what, want)
}

// stored returns the encrypted view key the registry holds for an account.
func (k *keyChange) stored(u kcAccount) (kem, aes []byte) {
	kem, aes, err := rpcore.LookupAuditCiphertexts(k.client, k.registry, u.auth.From)
	k.must("stored copy", err)
	return kem, aes
}

func (k *keyChange) users() int {
	n, err := rpcore.GetUserCount(k.client, k.registry)
	k.must("user count", err)
	return n
}

// pay sends a private payment from a fresh payer.
func (k *keyChange) pay(label string, to kcAccount, amount int64) kcPayment {
	spend, err := rpcore.NewSpendKeyPair()
	k.must("payer's spend key", err)
	view, err := rpcore.NewViewKeyPair()
	k.must("payer's view key", err)
	return k.spend(label, depositFor(k.t, k.pwEnv, spend, view, big.NewInt(amount+1)), to, amount)
}

// spend pays amount out of a deposited note and keeps the change. The payer
// takes the recipient's keys from the registry, and one account sends every
// payment, as a relayer would. The payment's data is read back from the chain.
func (k *keyChange) spend(label string, note pwNote, to kcAccount, amount int64) kcPayment {
	keys, err := rpcore.LookupKeys(k.client, k.registry, to.auth.From)
	k.must("recipient's keys", err)
	spend, view, zero := note.spend, note.view, big.NewInt(0)
	path, err := loadVaultMerkleTree(k.t, k.client, k.vaultAddr, partialWithdrawDepth).GenerateProof(note.commit)
	k.must("Merkle path", err)
	res, err := rpcore.NewPaymentClient("").BoundPaymentProof(
		vaultInt(k.vaultAddr), zero,
		[]*big.Int{note.value},
		[]rpcore.KeyPair{{PrivateKey: spend.PrivateKey, PublicKey: spend.PublicKey}},
		[]*big.Int{note.salt},
		[]*big.Int{big.NewInt(amount), new(big.Int).Sub(note.value, big.NewInt(amount))},
		[]*big.Int{keys.SpendKey, spend.PublicKey},
		[][]byte{keys.ViewKey, view.EncapsKey},
		partialWithdrawDepth, []*rpcore.MerkleProof{path}, []*big.Int{zero}, k.tokenId)
	k.must("payment proof", err)

	proof := proofStringsToOnchain(k.t, res.Proof)
	dvp := common.HexToAddress(loadOnchainReceipts(k.t)["EnygmaDvp"].ContractAddress)
	sent, err := submitPayment(k.client, k.owner, loadOnchainABI(k.t, "EnygmaDvp"), dvp, ProofReceipt{
		Proof:           SnarkProof{A: G1Point(proof.A), B: G2Point(proof.B), C: G1Point(proof.C)},
		Statement:       res.ContractStatement(),
		NumberOfInputs:  big.NewInt(int64(res.NumberOfInputs)),
		NumberOfOutputs: big.NewInt(int64(res.NumberOfOutputs)),
	}, zero, res.CipherText, res.EncTxData)
	k.must("payment", err)

	receipt, err := k.client.TransactionReceipt(k.ctx, sent.TxHash)
	k.must("payment receipt", err)
	events := paymentEventsIn(k.t, receipt.Logs, dvp)
	if receipt.Status != types.ReceiptStatusSuccessful || len(events) != 1 {
		k.t.Fatalf("%s: status %d with %d payment events", label, receipt.Status, len(events))
	}
	k.t.Logf("   %s: %d tokens, tx %s", label, amount, sent.TxHash)
	return kcPayment{label, to.auth.From, amount, sent.TxHash, events}
}

// reads works the way the auditor does. It opens every account's copy in the
// registry with a reading key, then tries each view key it got on the payment.
// It returns the amount, or 0 if no view key opened the payment.
func (k *keyChange) reads(key *mlkem.DecapsulationKey768, p kcPayment) int64 {
	accounts, err := rpcore.AuditRegistrations(k.client, k.registry, key)
	k.must("AuditRegistrations", err)
	for _, a := range accounts {
		if !a.Opens() {
			continue
		}
		notes, err := dvpcore.ScanForErc20Notes(a.ViewKey, a.Keys.SpendKey, p.events)
		k.must("scan", err)
		if len(notes) == 1 {
			if a.User != p.to {
				k.t.Fatalf("%s opened with the view key of %s, not the recipient's", p.label, a.User)
			}
			return notes[0].Amount.Int64()
		}
	}
	return 0
}

// expect checks what a reading key gets out of each payment. 0 means nothing.
func (k *keyChange) expect(who string, key *mlkem.DecapsulationKey768, payments []kcPayment, want ...int64) {
	k.t.Helper()
	for i, p := range payments {
		got := k.reads(key, p)
		if got != want[i] {
			k.t.Fatalf("%s on %s: got %d, want %d", who, p.label, got, want[i])
		}
		result := "can't read it"
		if got != 0 {
			result = fmt.Sprintf("reads the amount, %d", got)
		}
		k.t.Logf("   %s, %s: %s", who, p.label, result)
	}
}

// approver checks which auditor the registry names for an account.
func (k *keyChange) approver(who string, u kcAccount, want *rpcore.AuditorKeyPair, name string) {
	k.t.Helper()
	got, err := rpcore.AttesterOf(k.client, k.registry, u.auth.From)
	k.must("attesterOf", err)
	if got != want.Signer {
		k.t.Fatalf("%s: the registry names %s, want auditor %s", who, got, name)
	}
	k.t.Logf("   the registry says auditor %s approved %s's account", name, who)
}

func TestAuditorKeyChange(t *testing.T) {
	k := newKeyChange(t)
	a, b, c := k.auditor(), k.auditor(), k.auditor()
	b.DecapsKey, b.EncapsKey = a.DecapsKey, a.EncapsKey
	oldKey, newKey := a.DecapsKey, c.DecapsKey
	before := k.users()

	t.Log("1. Auditor A approves accounts and reads payments")
	k.takeOver(a)
	bob := k.account()
	k.must("Bob registers", k.register(bob, a))
	p1 := k.pay("payment 1 (to Bob, before any change)", bob, 31)
	k.expect("old reading key", oldKey, []kcPayment{p1}, 31)

	t.Log("2. Auditor B takes over with a new signing key and A's reading key")
	k.takeOver(b)
	kem, aes := k.stored(bob)
	sig, err := k.approve(b, bob, kem, aes)
	k.must("B opens Bob's stored copy", err)
	k.must("B approves Bob's old account", rpcore.Attest(k.client, k.owner, k.registry, bob.auth.From, sig))
	k.approver("Bob", bob, b, "B")
	carol := k.account()
	k.refused("Carol registers with A's approval", "InvalidAttestation", k.register(carol, a))
	k.must("Carol registers with B's approval", k.register(carol, b))
	p2 := k.pay("payment 2 (to Carol, who joined under B)", carol, 32)
	k.expect("handed-over reading key", b.DecapsKey, []kcPayment{p1, p2}, 31, 32)

	t.Log("3. Auditor C takes over with a new signing key and a new reading key")
	k.takeOver(c)
	dave := k.account()
	k.refused("Dave registers with B's approval", "InvalidAttestation", k.register(dave, b))
	k.must("Dave registers with C's approval", k.register(dave, c))
	p3 := k.pay("payment 3 (to Bob, after both keys changed)", bob, 33)
	p4 := k.pay("payment 4 (to Dave, who joined under C)", dave, 34)

	t.Log("4. Each reading key tries every payment")
	all := []kcPayment{p1, p2, p3, p4}
	k.expect("old reading key", oldKey, all, 31, 32, 33, 0)
	k.expect("new reading key", newKey, all, 0, 0, 0, 34)
	k.approver("Bob", bob, b, "B")
	k.approver("Carol", carol, b, "B")
	k.approver("Dave", dave, c, "C")

	k.moveToNewKey(bob, c, []kcPayment{p1, p3})
	k.handOver(bob, oldKey, c, []kcPayment{p1, p3})

	if added := k.users() - before; added != 3 {
		t.Fatalf("%d accounts were added, want Bob, Carol and Dave only", added)
	}
}

// moveToNewKey calls every registry function that can change an account
// (register, importUser and attest) and checks that none of them puts Bob's
// account under auditor c's reading key.
func (k *keyChange) moveToNewKey(bob kcAccount, c *rpcore.AuditorKeyPair, payments []kcPayment) {
	k.t.Log("5. Can Bob's account move to the new reading key inside the registry?")
	kem, aes := k.stored(bob)
	k.refused("Bob registers again from the same address", "AlreadyRegistered", k.register(bob, c))
	other := k.account()
	other.spend, other.view = bob.spend, bob.view
	k.refused("Bob registers the same spend key from a second address", "PkSpendTaken", k.register(other, c))
	newKem, newAes, err := rpcore.EncryptViewKeyForAuditor(c.EncapsKey, bob.view.DecapsKey)
	k.must("encrypt Bob's view key to C", err)
	k.refused("the owner imports a new copy for Bob", "AlreadyRegistered",
		rpcore.ImportUser(k.client, k.owner, k.registry, bob.auth.From, bob.spend.PublicKey, bob.view.EncapsKey, newKem, newAes))

	if _, err := k.approve(c, bob, kem, aes); !errors.Is(err, rpcore.ErrEscrowUnreadable) {
		k.t.Fatalf("C approves Bob's stored copy: want %v, got %v", rpcore.ErrEscrowUnreadable, err)
	}
	k.t.Log("   C asks Rayls' auditor code to approve Bob's account: refused, C can't open the stored copy")
	// The registry checks the signature, not whether the signer can read. So sign
	// by hand with C's key, without Rayls' auditor code. That must not make Bob's
	// account readable.
	digest := rpcore.AttestationDigest(big.NewInt(hardhatChainID), k.registry, bob.auth.From, bob.spend.PublicKey, bob.view.EncapsKey, kem, aes)
	sig, err := crypto.Sign(digest.Bytes(), c.SignKey)
	k.must("C signs without opening the copy", err)
	k.must("the registry takes that approval", rpcore.Attest(k.client, k.owner, k.registry, bob.auth.From, sig))
	k.t.Log("   this test signs by hand with C's key, skipping Rayls' auditor code: the registry takes the signature")
	k.approver("Bob", bob, c, "C")
	k.expect("new reading key after that approval", c.DecapsKey, payments, 0, 0)

	nowKem, nowAes := k.stored(bob)
	if !bytes.Equal(kem, nowKem) || !bytes.Equal(aes, nowAes) {
		k.t.Fatal("Bob's stored copy changed")
	}
	k.t.Log("   Bob's stored copy is byte for byte the same")

	var writes []string
	for name, m := range k.registryABI.Methods {
		if !m.IsConstant() {
			writes = append(writes, name)
		}
	}
	sort.Strings(writes)
	got := strings.Join(writes, ", ")
	if want := "attest, closeImport, importUser, register, setAuditorSigner, setRegistrationFee, withdrawFees"; got != want {
		k.t.Fatalf("the registry's write functions are %s, want %s", got, want)
	}
	k.t.Logf("   every function that writes to the registry: %s", got)
}

// handOver has the old auditor pass Bob's view key to auditor c, off chain.
func (k *keyChange) handOver(bob kcAccount, oldKey *mlkem.DecapsulationKey768, c *rpcore.AuditorKeyPair, payments []kcPayment) {
	k.t.Log("6. The old auditor passes Bob's view key on, encrypted to the new reading key")
	kem, aes := k.stored(bob)
	view, err := rpcore.AuditorDecryptViewKey(oldKey, kem, aes)
	k.must("the old auditor opens Bob's copy", err)
	kem, aes, err = rpcore.EncryptViewKeyForAuditor(c.EncapsKey, view)
	k.must("encrypt it to C", err)
	passed, err := rpcore.AuditorDecryptViewKey(c.DecapsKey, kem, aes)
	k.must("C opens it", err)
	for _, p := range payments {
		notes, err := dvpcore.ScanForErc20Notes(passed, bob.spend.PublicKey, p.events)
		k.must("scan", err)
		if len(notes) != 1 || notes[0].Amount.Int64() != p.amount {
			k.t.Fatalf("C on %s with Bob's view key: %d notes", p.label, len(notes))
		}
		k.t.Logf("   new auditor with Bob's view key, %s: reads the amount, %s", p.label, notes[0].Amount)
	}
}
