package main

import (
	"context"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/store"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
)

// testFleet is a fleet with fake clients, a fake gateway and real stores.
type testFleet struct {
	*fleet
	out *syncBuffer
}

func newTestFleet(t *testing.T, gatewayURL string, maxDevices int) *testFleet {
	t.Helper()
	dir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(dir, devicesDir), 0o700); err != nil {
		t.Fatal(err)
	}
	return fleetOn(t, dir, gatewayURL, maxDevices)
}

func fleetOn(t *testing.T, dir, gatewayURL string, maxDevices int) *testFleet {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	out := &syncBuffer{}
	c := config{gateway: gatewayURL, secret: testSecret, storeKey: testKey, stateDir: dir, maxDevices: maxDevices}
	f := newFleet(ctx, c, newGateway(c, testKeys(t)), log.New(out, "", 0))
	f.pause = func(int) time.Duration { return time.Hour }
	f.newClient = func(*store.Device, waLog.Logger, func(any) bool) linkedDevice {
		return &fakeDevice{codes: make(chan whatsmeow.QRChannelItem, 8)}
	}
	t.Cleanup(func() { f.shutdown(); cancel() })
	return &testFleet{fleet: f, out: out}
}

// seedDevice leaves a paired device of one org in its folder.
func seedDevice(t *testing.T, stateDir, org, phone string) string {
	t.Helper()
	dir := filepath.Join(stateDir, devicesDir, org)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	s := testOrgStore(t, dir, org)
	d := testDevice(t, s, phone, "100000000000"+phone[len(phone)-3:])
	_ = s.Close()
	return d.ID.String()
}

func (f *testFleet) device(t *testing.T, org string) *device {
	t.Helper()
	f.mu.Lock()
	defer f.mu.Unlock()
	d := f.devices[org]
	if d == nil {
		t.Fatalf("no device for %s", org)
	}
	return d
}

func (f *testFleet) fake(t *testing.T, org string) *fakeDevice {
	t.Helper()
	d := f.device(t, org)
	d.mu.Lock()
	defer d.mu.Unlock()
	return d.client.(*fakeDevice)
}

// on gives one event to the handler of the device of one org, as whatsmeow does.
func (f *testFleet) on(t *testing.T, org string, evt any) bool {
	t.Helper()
	return f.device(t, org).relay.onEvent(evt)
}

func (f *testFleet) state(org string) string {
	_, body := f.status(org)
	return body.(statusBody).State
}

// twoDevices is a fleet with the paired devices of two orgs, both connected.
func twoDevices(t *testing.T, d *door) (*testFleet, string, string) {
	t.Helper()
	f := newTestFleet(t, d.URL, 20)
	jidA := seedDevice(t, f.cfg.stateDir, testOrg, "15550000001")
	jidB := seedDevice(t, f.cfg.stateDir, otherOrg, "15550000002")
	if n := f.load(); n != 2 {
		t.Fatalf("%d devices started:\n%s", n, f.out)
	}
	for _, org := range []string{testOrg, otherOrg} {
		eventually(t, "a connect", func() bool { return f.fake(t, org).did() == "connect" })
		f.on(t, org, &events.Connected{})
		if f.state(org) != "connected" {
			t.Fatalf("%s is %s", org, f.state(org))
		}
	}
	return f, jidA, jidB
}

// Done-when 3: a message of the device of org A goes with the header of org A
// only, and names the device of org A.
func TestAMessageGoesWithTheHeaderOfItsOrgOnly(t *testing.T) {
	d := newDoor(t, 200)
	f, jidA, jidB := twoDevices(t, d)
	if !f.on(t, testOrg, groupEvent(textOf("from A"))) || !f.on(t, otherOrg, groupEvent(textOf("from B"))) {
		t.Fatal("a message was not acknowledged")
	}
	got := d.got()
	d.mu.Lock()
	orgs := slices.Clone(d.orgs)
	d.mu.Unlock()
	if len(got) != 2 || !slices.Equal(orgs, []string{testOrg, otherOrg}) {
		t.Fatalf("the door got %+v with %v", got, orgs)
	}
	if got[0].Device != jidA || got[0].Messages[0].Body != "from A" || got[1].Device != jidB || got[1].Messages[0].Body != "from B" {
		t.Errorf("the door got %+v", got)
	}
	// Each device said `paired` and `connected` with its own header first.
	d.mu.Lock()
	events, eventOrgs := slices.Clone(d.events), slices.Clone(d.eventOrgs)
	d.mu.Unlock()
	for i, e := range events {
		want := map[string]string{jidA: testOrg, jidB: otherOrg}[e.Device]
		if eventOrgs[i] != want {
			t.Errorf("the event %s of %s went with the header of %s", e.Event, e.Device, eventOrgs[i])
		}
	}
}

// Rule 10: no message of a device before a signed 2xx to `paired`.
func TestNoMessageBeforeTheGatewayTookPaired(t *testing.T) {
	d := newDoor(t, 200)
	d.eventAnswer.Store(503)
	f := newTestFleet(t, d.URL, 20)
	seedDevice(t, f.cfg.stateDir, testOrg, "15550000001")
	f.load()
	f.on(t, testOrg, &events.Connected{})
	if f.on(t, testOrg, groupEvent(textOf("early"))) || len(d.got()) != 0 {
		t.Fatalf("a message passed before `paired`: %+v", d.got())
	}
	// The gateway takes the events now. The held message goes after them.
	d.eventAnswer.Store(200)
	r := f.device(t, testOrg).relay
	if !r.sendHeld() {
		t.Fatal("the held line did not move")
	}
	heard := d.heard()
	if len(d.got()) != 1 || len(heard) < 2 || heard[len(heard)-2].Event != "paired" || heard[len(heard)-1].Event != "connected" {
		t.Errorf("the door heard %+v and got %+v", heard, d.got())
	}
	if before, _ := readState(statePath(f.device(t, testOrg).dir)); !before.Announced {
		t.Error("the state file does not keep `paired`")
	}
}

// Done-when 4: a logout, a ban or a panic in the device of org A stops that
// device only. The device of org B keeps its connection, and nothing exits.
func TestTheEndOfOneDeviceLeavesTheOther(t *testing.T) {
	for name, c := range map[string]struct {
		evt   any
		state string
	}{
		"a logout":                          {&events.LoggedOut{Reason: events.ConnectFailureLoggedOut}, "logged_out"},
		"a ban":                             {&events.TemporaryBan{Code: events.TempBanSentToTooManyPeople}, "banned"},
		"a stream that another client took": {&events.StreamReplaced{}, "disconnected"},
	} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			f, jidA, _ := twoDevices(t, d)
			fakeB := f.fake(t, otherOrg)
			dirA := f.device(t, testOrg).dir
			f.on(t, testOrg, c.evt)
			eventually(t, "the end of A", func() bool { return f.state(testOrg) == c.state })
			if f.state(otherOrg) != "connected" || fakeB.did() != "connect" {
				t.Errorf("B is %s and did %q", f.state(otherOrg), fakeB.did())
			}
			if !f.on(t, otherOrg, groupEvent(textOf("B goes on"))) {
				t.Error("B took no message")
			}
			eventually(t, "the event of A", func() bool {
				for _, e := range d.heard() {
					if e.Event == c.state && e.Device == jidA {
						return true
					}
				}
				return false
			})
			_, err := os.Stat(storePath(dirA))
			if gone := os.IsNotExist(err); gone != (c.state != "disconnected") {
				t.Errorf("the store of A is gone: %v", gone)
			}
			if c.state != "disconnected" {
				// A new start reads the mark, and a new pairing replaces it.
				again := fleetOn(t, f.cfg.stateDir, d.URL, 20)
				again.load()
				if got := again.state(testOrg); got != c.state {
					t.Errorf("after a restart A is %s", got)
				}
				if status, _ := again.pair(testOrg); status != http.StatusOK || again.state(testOrg) != "pairing" {
					t.Errorf("a new pairing got %d", status)
				}
			}
		})
	}
	t.Run("a panic", func(t *testing.T) {
		d := newDoor(t, 200)
		f, _, _ := twoDevices(t, d)
		f.device(t, testOrg).relay.gateway = nil // the next message of A panics
		if f.on(t, testOrg, groupEvent(textOf("A"))) {
			t.Error("A acknowledged a message that it did not handle")
		}
		if !f.on(t, otherOrg, groupEvent(textOf("B"))) || f.state(otherOrg) != "connected" {
			t.Error("B stopped")
		}
		safely(f.log, func() { panic("a task of A") })
		if !strings.Contains(f.out.String(), "a device task failed") {
			t.Error("a panic of a task left no line")
		}
	})
}

// Done-when 5: a gateway that does not take a message of org A holds the line
// of device A only.
func TestAHoldOfOneDeviceHoldsNoOther(t *testing.T) {
	d := newDoor(t, 200)
	f, _, _ := twoDevices(t, d)
	d.refuse(testOrg, 503)
	if f.on(t, testOrg, groupEvent(textOf("A"))) {
		t.Fatal("A acknowledged a message that the gateway did not take")
	}
	eventually(t, "A leaves WhatsApp", func() bool { return strings.Contains(f.fake(t, testOrg).did(), "disconnect") })
	if !f.on(t, otherOrg, groupEvent(textOf("B"))) {
		t.Error("the line of B waits too")
	}
	if strings.Contains(f.fake(t, otherOrg).did(), "disconnect") || f.state(otherOrg) != "connected" {
		t.Errorf("B did %q", f.fake(t, otherOrg).did())
	}
	if f.state(testOrg) != "disconnected" {
		t.Errorf("A is %s", f.state(testOrg))
	}
}

// Done-when 6: a store of org A in the folder of org B does not open, and a
// store with another key does not open either. The service goes on.
func TestAStoreInTheWrongFolderDoesNotOpen(t *testing.T) {
	d := newDoor(t, 200)
	f := newTestFleet(t, d.URL, 20)
	seedDevice(t, f.cfg.stateDir, testOrg, "15550000001")
	if err := os.Rename(f.folder(testOrg), f.folder(otherOrg)); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(f.cfg.stateDir, devicesDir, "NOT-AN-ORG"), 0o700); err != nil {
		t.Fatal(err)
	}
	if n := f.load(); n != 0 {
		t.Fatalf("%d devices started", n)
	}
	if f.state(otherOrg) != "none" || f.state(testOrg) != "none" {
		t.Error("a device of the wrong store runs")
	}
	if !strings.Contains(f.out.String(), errStoreOrg.Error()) || !strings.Contains(f.out.String(), "2 device folders did not open") {
		t.Errorf("log %q", f.out)
	}
	if _, err := os.Stat(storePath(f.folder(otherOrg))); err != nil {
		t.Error("the refused store was deleted")
	}
	// Another key: the same refusal.
	g := newTestFleet(t, d.URL, 20)
	g.cfg.storeKey = otherKey
	seedDevice(t, g.cfg.stateDir, testOrg, "15550000001")
	if n := g.load(); n != 0 || !strings.Contains(g.out.String(), errStoreKey.Error()) {
		t.Errorf("%d started, log %q", n, g.out)
	}
}

// Done-when 9: `adopt` moves the device of the old layout, and keeps its
// pairing. Then the device sends `paired` and `connected` before a message.
func TestAdoptMovesTheOldDevice(t *testing.T) {
	env := goodEnv(t)
	getenv := func(n string) string { return env[n] }
	state := env["WA_GROUP_TRIAL_STATE_DIR"]
	if err := os.MkdirAll(state, 0o700); err != nil {
		t.Fatal(err)
	}
	// The old layout: one store, with no org, and its state file.
	old := testStore(t, filepath.Join(state, storeFile), testKey)
	want := testDevice(t, old, "15550000001", "100000000000001").ID.String()
	if err := old.stopGroup(context.Background(), "120363000000000009@g.us"); err != nil {
		t.Fatal(err)
	}
	_ = old.Close()
	if err := os.WriteFile(filepath.Join(state, stateFile), []byte(`{"updated_at":"2026-12-01T00:00:00Z"}`), 0o600); err != nil {
		t.Fatal(err)
	}
	// A running copy holds the lock, and then adopt refuses.
	lock, err := lockFolder(state)
	if err != nil {
		t.Fatal(err)
	}
	var out syncBuffer
	if code := start(context.Background(), []string{"adopt", testOrg}, getenv, log.New(&out, "", 0)); code != exitRefused {
		t.Errorf("adopt beside a running copy: exit %d", code)
	}
	_ = lock.Close()

	if code := start(context.Background(), []string{"adopt", testOrg}, getenv, log.New(&out, "", 0)); code != exitDone {
		t.Fatalf("exit %d: %s", code, out.String())
	}
	if _, err := os.Stat(filepath.Join(state, storeFile)); !os.IsNotExist(err) {
		t.Error("the old store is still there")
	}
	dir := filepath.Join(state, devicesDir, testOrg)
	for _, name := range []string{storeFile, stateFile} {
		if _, err := os.Stat(filepath.Join(dir, name)); err != nil {
			t.Errorf("%s did not move", name)
		}
	}
	moved := testOrgStore(t, dir, testOrg)
	again, err := moved.GetFirstDevice(context.Background())
	if err != nil || again.ID == nil || again.ID.String() != want {
		t.Fatalf("the moved store holds another device: %v", err)
	}
	if stopped, _ := moved.stoppedGroups(context.Background()); !stopped["120363000000000009@g.us"] {
		t.Error("the stopped group did not move")
	}
	_ = moved.Close()
	if got, _ := openDeviceStore(context.Background(), storePath(dir), otherOrg, testKey, true, waLog.Noop); got != nil {
		_ = got.Close()
		t.Error("the moved store opened for another org")
	}
	// A second run refuses: the folder exists, and no old store is left.
	for _, org := range []string{testOrg, otherOrg} {
		if code := start(context.Background(), []string{"adopt", org}, getenv, log.New(&out, "", 0)); code != exitRefused {
			t.Errorf("adopt %s again: exit %d", org, code)
		}
	}
	if strings.Contains(out.String(), "15550000001") {
		t.Errorf("the log holds the phone: %s", out.String())
	}

	// The next start: `paired`, then `connected`, then the message.
	d := newDoor(t, 200)
	f := fleetOn(t, state, d.URL, 20)
	if n := f.load(); n != 1 {
		t.Fatalf("%d devices started", n)
	}
	f.on(t, testOrg, &events.Connected{})
	if !f.on(t, testOrg, groupEvent(textOf("after the move"))) {
		t.Fatal("the message was not acknowledged")
	}
	heard := d.heard()
	if len(heard) != 2 || heard[0] != (deviceEvent{Device: want, Event: "paired"}) || heard[1].Event != "connected" || heard[1].Device != want {
		t.Errorf("the door heard %+v", heard)
	}
	if got := d.got(); len(got) != 2 || got[0].Gap == nil || got[1].Messages[0].Body != "after the move" {
		t.Errorf("the door got %+v (a gap of the time away, then the message)", got)
	}
}

// Rule 9 and R5: an org name that is not a lowercase UUID never names a path.
func TestAnOrgNamesNoPathOutsideItsFolder(t *testing.T) {
	f := newTestFleet(t, "http://127.0.0.1:1", 20)
	for _, org := range []string{"..", "../x", "a/b", "00000000-0000-4000-8000-000000000AAA", ""} {
		if orgShape.MatchString(org) {
			t.Errorf("%q passes", org)
		}
	}
	if _, err := openDeviceStore(context.Background(), filepath.Join(t.TempDir(), storeFile), "../x", testKey, true, waLog.Noop); err == nil {
		t.Error("a store opened for a bad org")
	}
	_ = f
}

func fakeGroups() []*types.GroupInfo {
	return []*types.GroupInfo{
		{JID: testGroup, GroupName: types.GroupName{Name: "CANARY-title"}, Participants: make([]types.GroupParticipant, 3)},
		{JID: types.NewJID("120363000000000002", types.GroupServer), GroupName: types.GroupName{Name: "Quiet"}, ParticipantCount: 12},
	}
}

// Review P1: a pairing that comes while a logout runs gets 409, and the logout
// deletes no folder of a new pairing.
func TestAPairingWaitsForALogout(t *testing.T) {
	d := newDoor(t, 200)
	f, _, _ := twoDevices(t, d)
	fake := f.fake(t, testOrg)
	gate := make(chan struct{})
	fake.mu.Lock()
	fake.logoutGate = gate
	fake.mu.Unlock()
	done := make(chan struct{})
	go func() { f.logout(testOrg); close(done) }()
	eventually(t, "the logout at WhatsApp", func() bool { return strings.Contains(fake.did(), "logout") })
	if status, body := f.pair(testOrg); status != http.StatusConflict || body.(errorBody).Error != "exists" {
		t.Errorf("a pairing during a logout got %d %v", status, body)
	}
	if _, err := os.Stat(storePath(f.folder(testOrg))); err != nil {
		t.Error("the store went before the logout ended")
	}
	close(gate)
	<-done
	if _, err := os.Stat(f.folder(testOrg)); !os.IsNotExist(err) || f.state(testOrg) != "none" {
		t.Fatal("the logout left the folder or the entry")
	}
	if status, _ := f.pair(testOrg); status != http.StatusOK {
		t.Errorf("a pairing after the logout got %d", status)
	}
	if _, err := os.Stat(storePath(f.folder(testOrg))); err != nil {
		t.Error("the new pairing has no store")
	}
	if f.state(otherOrg) != "connected" {
		t.Error("B stopped")
	}
}

// Review P2: a pairing never deletes a store that the start did not open. It
// moves the folder aside, and the next start skips it.
func TestAPairingMovesARefusedStoreAside(t *testing.T) {
	d := newDoor(t, 200)
	f := newTestFleet(t, d.URL, 20)
	seedDevice(t, f.cfg.stateDir, testOrg, "15550000001")
	if err := os.Rename(f.folder(testOrg), f.folder(otherOrg)); err != nil {
		t.Fatal(err)
	}
	if n := f.load(); n != 0 {
		t.Fatalf("%d devices started", n)
	}
	if status, _ := f.pair(otherOrg); status != http.StatusOK {
		t.Fatalf("the pairing got %d", status)
	}
	aside, _ := filepath.Glob(filepath.Join(f.cfg.stateDir, devicesDir, ".refused-"+otherOrg+"-*"))
	if len(aside) != 1 {
		t.Fatalf("moved aside: %v", aside)
	}
	if info, err := os.Stat(aside[0]); err != nil || info.Mode().Perm() != 0o700 {
		t.Errorf("the folder aside: %v", err)
	}
	if _, err := os.Stat(storePath(aside[0])); err != nil {
		t.Error("the refused store is gone")
	}
	again := fleetOn(t, f.cfg.stateDir, d.URL, 20)
	again.load()
	if strings.Contains(again.out.String(), "did not open") {
		t.Errorf("the start read the folder aside: %s", again.out)
	}
}
