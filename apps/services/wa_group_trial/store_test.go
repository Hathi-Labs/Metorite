package main

import (
	"bytes"
	"context"
	"database/sql"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"go.mau.fi/whatsmeow/proto/waAdv"
	"go.mau.fi/whatsmeow/store"
	"go.mau.fi/whatsmeow/types"
	waLog "go.mau.fi/whatsmeow/util/log"
)

var (
	testKey  = strings.Repeat("0f", 32) + strings.Repeat("a1", 32)
	otherKey = strings.Repeat("0f", 32) + strings.Repeat("a2", 32)
)

func testStore(t *testing.T, path, key string) *sessionStore {
	t.Helper()
	s, err := openStore(context.Background(), path, key, waLog.Noop)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = s.Close() })
	return s
}

// testDevice saves a device that looks paired.
func testDevice(t *testing.T, s *sessionStore, phone, lid string) *store.Device {
	t.Helper()
	d := s.NewDevice()
	id := types.NewJID(phone, types.DefaultUserServer)
	id.Device = 7
	d.ID = &id
	d.LID = types.NewJID(lid, types.HiddenUserServer)
	d.LID.Device = 7
	d.Account = &waAdv.ADVSignedDeviceIdentity{
		Details: []byte{1}, AccountSignature: make([]byte, 64),
		AccountSignatureKey: make([]byte, 32), DeviceSignature: make([]byte, 64),
	}
	if err := d.Save(context.Background()); err != nil {
		t.Fatal(err)
	}
	return d
}

func TestTheStoreFileHoldsNoPlainText(t *testing.T) {
	const marker = "CANARY-plain-text-marker"
	dir := t.TempDir()
	path := filepath.Join(dir, storeFile)
	s := testStore(t, path, testKey)
	d := testDevice(t, s, "919800000001", "1234567890")
	d.PushName = marker
	if err := d.Save(context.Background()); err != nil {
		t.Fatal(err)
	}
	scan := func(when string) {
		files, err := os.ReadDir(dir)
		if err != nil || len(files) == 0 {
			t.Fatalf("%s: no file to scan (%v)", when, err)
		}
		for _, f := range files {
			raw, err := os.ReadFile(filepath.Join(dir, f.Name()))
			if err != nil {
				t.Fatal(err)
			}
			for _, plain := range []string{marker, "SQLite format 3", "919800000001", "whatsmeow_device", testKey} {
				if bytes.Contains(raw, []byte(plain)) {
					t.Errorf("%s: %s holds %q in plain text", when, f.Name(), plain)
				}
			}
		}
	}
	scan("open")
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	scan("closed")

	// The right key reads it again.
	again, err := testStore(t, path, testKey).GetFirstDevice(context.Background())
	if err != nil || again.ID == nil || again.PushName != marker {
		t.Fatalf("the store did not read back: %v", err)
	}
}

func TestTheStoreDoesNotOpenWithoutItsKey(t *testing.T) {
	path := filepath.Join(t.TempDir(), storeFile)
	s := testStore(t, path, testKey)
	testDevice(t, s, "919800000001", "1234567890")
	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	before, _ := os.ReadFile(path)
	for name, key := range map[string]string{"a wrong key": otherKey, "no key": "", "a short key": "0f0f"} {
		s, err := openStore(context.Background(), path, key, waLog.Noop)
		if err == nil {
			_ = s.Close()
			t.Fatalf("the store opened with %s", name)
		}
		if strings.Contains(err.Error(), key) && key != "" {
			t.Errorf("the error of %s shows the key", name)
		}
	}
	if after, _ := os.ReadFile(path); !bytes.Equal(before, after) {
		t.Error("a refused open changed the file")
	}
	_, err := openStore(context.Background(), path, otherKey, waLog.Noop)
	if !errors.Is(err, errStoreKey) {
		t.Errorf("got %v", err)
	}
}

func TestAPlainStoreIsRefused(t *testing.T) {
	path := filepath.Join(t.TempDir(), storeFile)
	db, err := sql.Open("sqlite3", "file:"+path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := db.Exec("CREATE TABLE x (y)"); err != nil {
		t.Fatal(err)
	}
	_ = db.Close()
	if _, err := openStore(context.Background(), path, testKey, waLog.Noop); !errors.Is(err, errStorePlain) {
		t.Errorf("got %v", err)
	}
}

func TestAStoppedGroupStaysStopped(t *testing.T) {
	path := filepath.Join(t.TempDir(), storeFile)
	ctx := context.Background()
	s := testStore(t, path, testKey)
	for range 2 {
		if err := s.stopGroup(ctx, "120363000000000001@g.us"); err != nil {
			t.Fatal(err)
		}
	}
	_ = s.Close()
	got, err := testStore(t, path, testKey).stoppedGroups(ctx)
	if err != nil || len(got) != 1 || !got["120363000000000001@g.us"] {
		t.Errorf("got %v, %v", got, err)
	}
}

// testOrgStore opens the store of one org folder, and claims it for the org.
func testOrgStore(t *testing.T, dir, org string) *sessionStore {
	t.Helper()
	s, err := openDeviceStore(context.Background(), filepath.Join(dir, storeFile), org, testKey, true, waLog.Noop)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = s.Close() })
	return s
}

// Done-when 6: each store opens only with the key, and only for its org.
func TestAStoreOpensForItsOwnOrgOnly(t *testing.T) {
	ctx := context.Background()
	path := filepath.Join(t.TempDir(), storeFile)
	s, err := openDeviceStore(ctx, path, testOrg, testKey, true, waLog.Noop)
	if err != nil {
		t.Fatal(err)
	}
	testDevice(t, s, "15550000001", "100000000000001")
	_ = s.Close()
	for name, c := range map[string]struct {
		org, key string
		claim    bool
		want     error
	}{
		"its own org":              {testOrg, testKey, false, nil},
		"its own org with a claim": {testOrg, testKey, true, nil},
		"another org":              {otherOrg, testKey, false, errStoreOrg},
		"another org with a claim": {otherOrg, testKey, true, errStoreOrg},
		"a folder name of no org":  {"../" + testOrg, testKey, false, errStoreOrg},
		"another key":              {testOrg, otherKey, false, errStoreKey},
	} {
		s, err := openDeviceStore(ctx, path, c.org, c.key, c.claim, waLog.Noop)
		if !errors.Is(err, c.want) {
			t.Errorf("%s: got %v", name, err)
		}
		if err == nil {
			_ = s.Close()
		}
	}
	// A store that records no org opens only with a claim.
	bare := filepath.Join(t.TempDir(), storeFile)
	_ = testStore(t, bare, testKey).Close()
	if _, err := openDeviceStore(ctx, bare, testOrg, testKey, false, waLog.Noop); !errors.Is(err, errStoreOrg) {
		t.Errorf("a store with no org opened: %v", err)
	}
}
