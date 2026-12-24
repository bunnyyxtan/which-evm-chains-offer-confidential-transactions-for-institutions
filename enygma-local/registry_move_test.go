package tests

// TestRegistryMove is my own check, kept outside Rayls' code. It shares the
// helpers in key_change_test.go. run.sh copies both in and runs them.
//
// Rayls' notes give a second way to change auditors (protocol_description.md,
// "Moving from an earlier registry"). The owner starts a new registry and
// copies the accounts over with importUser, and the new auditor checks and
// signs each copy. Who can read which payment after that?
//
// Auditor A runs the old registry. Auditor C has a new signing key and a new
// reading key, and runs the new one. There are three ways to bring an account
// over, so each gets a new registry of its own, deployed here from Rayls'
// contract. Payments go through the same pool all along, and a payer takes the
// recipient's keys from whichever registry the payer uses.

import (
	"crypto/mlkem"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"strings"
	"testing"

	rpcore "github.com/raylsnetwork/enygma_retail_payments/src/core"

	"github.com/ethereum/go-ethereum/accounts/abi/bind"
	"github.com/ethereum/go-ethereum/common"
	"github.com/ethereum/go-ethereum/core/types"
)

// newRegistry deploys Rayls' registry contract with a as its auditor and
// returns the same setup looking at that registry.
func (k *keyChange) newRegistry(a *rpcore.AuditorKeyPair) *keyChange {
	data, err := os.ReadFile(userRegistryArtifact)
	k.must("read the registry's contract", err)
	var artifact struct {
		Bytecode string `json:"bytecode"`
	}
	k.must("parse the registry's contract", json.Unmarshal(data, &artifact))
	address, tx, _, err := bind.DeployContract(k.owner, k.registryABI, common.FromHex(artifact.Bytecode), k.client, a.Signer)
	k.must("deploy a registry", err)
	receipt, err := bind.WaitMined(k.ctx, k.client, tx)
	k.must("deploy a registry", err)
	if receipt.Status != types.ReceiptStatusSuccessful {
		k.t.Fatal("the registry was not deployed")
	}
	moved := *k
	moved.registry = address
	return &moved
}

// importFrom has sender copy an account from another registry, with its public
// keys unchanged and the encrypted view key given.
func (k *keyChange) importFrom(old *keyChange, sender *bind.TransactOpts, user common.Address, kem, aes []byte) error {
	keys, err := rpcore.LookupKeys(k.client, old.registry, user)
	k.must("keys in the old registry", err)
	return rpcore.ImportUser(k.client, sender, k.registry, user, keys.SpendKey, keys.ViewKey, kem, aes)
}

// notApproved checks that the registry holds an account without an approval.
func (k *keyChange) notApproved(who string, u kcAccount) {
	k.t.Helper()
	got, err := rpcore.AttesterOf(k.client, k.registry, u.auth.From)
	k.must("attesterOf", err)
	if got != (common.Address{}) {
		k.t.Fatalf("%s is approved by %s right after the import", who, got)
	}
	k.t.Logf("   %s is in the new registry, approved by nobody yet", who)
}

// sees checks which payments a reading key opens through this registry's
// copies. The numbers are the amounts it should read, 0 where it reads nothing.
func (k *keyChange) sees(who string, key *mlkem.DecapsulationKey768, payments []kcPayment, want ...int64) {
	k.t.Helper()
	var line []string
	for i, p := range payments {
		got := k.reads(key, p)
		if got != want[i] {
			k.t.Fatalf("%s on %s: got %d, want %d", who, p.label, got, want[i])
		}
		if got == 0 {
			line = append(line, fmt.Sprintf("%d no", i+1))
		} else {
			line = append(line, fmt.Sprintf("%d yes (%d)", i+1, got))
		}
	}
	k.t.Logf("   %-20s %s", who, strings.Join(line, ", "))
}

func TestRegistryMove(t *testing.T) {
	old := newKeyChange(t)
	a, c := old.auditor(), old.auditor()

	t.Log("1. Auditor A runs the old registry")
	old.takeOver(a)
	bob, carol := old.account(), old.account()
	old.must("Bob registers", old.register(bob, a))
	old.must("Carol registers", old.register(carol, a))
	p1 := old.pay("payment 1 (to Bob, before the move)", bob, 41)
	p2 := old.pay("payment 2 (to Carol, before the move)", carol, 42)

	t.Log("2. First way. The owner copies Bob to a new registry as he is")
	copied := old.newRegistry(c)
	kem, aes := old.stored(bob)
	copied.must("import Bob", copied.importFrom(old, old.owner, bob.auth.From, kem, aes))
	copied.notApproved("Bob", bob)
	if _, err := copied.approve(c, bob, kem, aes); !errors.Is(err, rpcore.ErrEscrowUnreadable) {
		t.Fatalf("C approves the plain copy: want %v, got %v", rpcore.ErrEscrowUnreadable, err)
	}
	t.Log("   C asks Rayls' auditor code to approve him: refused, C can't open the copy")
	p3 := copied.pay("payment 3 (to Bob, keys from the plain copy)", bob, 43)

	t.Log("3. Second way. A opens Bob's copy and encrypts his view key again, to C, before the import")
	handed := old.newRegistry(c)
	view, err := rpcore.AuditorDecryptViewKey(a.DecapsKey, kem, aes)
	old.must("A opens Bob's copy", err)
	newKem, newAes, err := rpcore.EncryptViewKeyForAuditor(c.EncapsKey, view)
	old.must("A encrypts it to C", err)
	handed.must("import Bob", handed.importFrom(old, old.owner, bob.auth.From, newKem, newAes))
	handed.notApproved("Bob", bob)
	elsewhere, err := copied.approve(c, bob, newKem, newAes)
	copied.must("C approves Bob for the other registry", err)
	handed.refused("C's approval made for another registry", "InvalidAttestation",
		rpcore.Attest(old.client, carol.auth, handed.registry, bob.auth.From, elsewhere))
	here, err := handed.approve(c, bob, newKem, newAes)
	handed.must("C opens Bob's new copy", err)
	handed.must("Carol sends in C's approval", rpcore.Attest(old.client, carol.auth, handed.registry, bob.auth.From, here))
	handed.approver("Bob", bob, c, "C")
	p4 := handed.pay("payment 4 (to Bob, keys from the registry with his new copy)", bob, 44)

	t.Log("4. Third way. Carol registers in a new registry herself, with a new view key")
	fresh := old.newRegistry(c)
	carolAgain := carol
	carolAgain.view, err = rpcore.NewViewKeyPair()
	fresh.must("Carol's new view key", err)
	fresh.must("Carol registers", fresh.register(carolAgain, c))
	fresh.approver("Carol", carol, c, "C")
	p5 := fresh.pay("payment 5 (to Carol, keys from her new registration)", carol, 45)
	p6 := old.pay("payment 6 (to Carol, by a payer who still uses the old registry)", carol, 46)

	t.Log("5. Each auditor tries all six payments through every registry")
	all := []kcPayment{p1, p2, p3, p4, p5, p6}
	old.sees("A, old registry", a.DecapsKey, all, 41, 42, 43, 44, 0, 46)
	copied.sees("A, first way", a.DecapsKey, all, 41, 0, 43, 44, 0, 0)
	handed.sees("A, second way", a.DecapsKey, all, 0, 0, 0, 0, 0, 0)
	fresh.sees("A, third way", a.DecapsKey, all, 0, 0, 0, 0, 0, 0)
	old.sees("C, old registry", c.DecapsKey, all, 0, 0, 0, 0, 0, 0)
	copied.sees("C, first way", c.DecapsKey, all, 0, 0, 0, 0, 0, 0)
	handed.sees("C, second way", c.DecapsKey, all, 41, 0, 43, 44, 0, 0)
	fresh.sees("C, third way", c.DecapsKey, all, 0, 0, 0, 0, 45, 0)

	t.Log("6. What the new registry refuses")
	handed.refused("Bob is imported a second time", "AlreadyRegistered", handed.importFrom(old, old.owner, bob.auth.From, kem, aes))
	handed.refused("Carol, who isn't the owner, imports herself", "NotOwner", handed.importFrom(old, carol.auth, carol.auth.From, kem, aes))
	handed.must("the owner closes the import", rpcore.CloseImport(old.client, old.owner, handed.registry))
	carolKem, carolAes := old.stored(carol)
	handed.refused("the owner imports Carol after closing", "ImportIsClosed", handed.importFrom(old, old.owner, carol.auth.From, carolKem, carolAes))
	if n := handed.users(); n != 1 {
		t.Fatalf("the new registry holds %d accounts, want only Bob", n)
	}
}
