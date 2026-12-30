package main

import (
	"context"
	"errors"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"go.mau.fi/whatsmeow/store"
	"go.mau.fi/whatsmeow/types"
	waLog "go.mau.fi/whatsmeow/util/log"
)

const (
	devicesDir = "devices"
	// tellTries is how often the service tries a wa-event of an end, such as
	// logged_out. No message waits for it.
	tellTries = 8
	// logoutWait leaves time in the 5 seconds of the control client.
	logoutWait = 4 * time.Second
)

// phase is where one device stands.
type phase int

const (
	phaseQR       phase = iota // a QR code runs
	phaseLinking               // the phone scanned it, and the first connection comes
	phaseRunning               // paired. Connected, or connecting again
	phaseStopped               // paired, and stopped until the next start of the service
	phaseEnded                 // WhatsApp logged it out or banned it. No store is left
	phaseRemoving              // a logout runs. The folder goes, and then the entry
)

// device is the linked device of one org, in devices/<org>/.
type device struct {
	org string
	dir string

	mu      sync.Mutex
	phase   phase
	ended   string // logged_out or banned
	qr      string // the newest code, in memory only
	qrUntil time.Time
	cancel  context.CancelFunc // ends each goroutine of this device
	store   *sessionStore
	self    *store.Device
	client  linkedDevice
	relay   *relay
}

// fleet holds the devices of every org. One lock guards the map. Each device
// has its own lock, and the fleet takes the lock of the map first.
type fleet struct {
	ctx       context.Context
	cfg       config
	gateway   *gateway
	log       *log.Logger
	quiet     waLog.Logger
	newClient newClient
	pause     func(try int) time.Duration
	now       func() time.Time

	mu      sync.Mutex
	devices map[string]*device
}

func newFleet(ctx context.Context, c config, g *gateway, out *log.Logger) *fleet {
	return &fleet{
		ctx: ctx, cfg: c, gateway: g, log: out, quiet: quietLog{out},
		newClient: newLinkedDevice, pause: pauseFor, now: time.Now,
		devices: map[string]*device{},
	}
}

// safely runs one goroutine of one device. A panic there would end the
// process, and each other device with it.
func safely(out *log.Logger, run func()) {
	defer func() {
		if recover() != nil {
			out.Print("a device task failed, and the service goes on")
		}
	}()
	run()
}

func (f *fleet) folder(org string) string {
	return filepath.Join(f.cfg.stateDir, devicesDir, org)
}

func storePath(dir string) string { return filepath.Join(dir, storeFile) }
func statePath(dir string) string { return filepath.Join(dir, stateFile) }

// removeStore deletes the session store of one folder, with its journal.
func removeStore(dir string) {
	for _, tail := range []string{"", "-wal", "-shm", "-journal"} {
		_ = os.Remove(storePath(dir) + tail)
	}
}

// load opens each device folder at the start. A folder that does not open
// stays as it is, and the service goes on without it.
func (f *fleet) load() int {
	f.mu.Lock()
	defer f.mu.Unlock()
	root := filepath.Join(f.cfg.stateDir, devicesDir)
	entries, err := os.ReadDir(root)
	if err != nil {
		return 0
	}
	started, refused := 0, 0
	for _, e := range entries {
		org := e.Name()
		if strings.HasPrefix(org, ".") {
			continue // a folder that a pairing moved aside (newPairing)
		}
		if !e.IsDir() || !orgShape.MatchString(org) {
			refused++
			continue
		}
		dir := f.folder(org)
		if _, err := os.Stat(storePath(dir)); err != nil {
			if before, ok := readState(statePath(dir)); ok && (before.Ended == "logged_out" || before.Ended == "banned") {
				f.devices[org] = &device{org: org, dir: dir, phase: phaseEnded, ended: before.Ended}
			} else {
				_ = os.RemoveAll(dir) // an empty folder of a pairing that ended
			}
			continue
		}
		s, err := openDeviceStore(f.ctx, storePath(dir), org, f.cfg.storeKey, false, f.quiet)
		if err != nil {
			refused++
			f.log.Print("a device store did not open: ", err)
			continue
		}
		self, err := s.GetFirstDevice(f.ctx)
		if err != nil {
			_ = s.Close()
			refused++
			continue
		}
		if self.ID == nil {
			// A pairing that never ended. Nothing in it is worth a key.
			_ = s.Close()
			_ = os.RemoveAll(dir)
			continue
		}
		d := &device{org: org, dir: dir, phase: phaseRunning, store: s, self: self}
		f.devices[org] = d
		f.run(d, runState(statePath(dir)))
		started++
	}
	if refused > 0 {
		f.log.Printf("%d device folders did not open", refused)
	}
	return started
}

// runState starts the state file of a run. It carries the start of a time
// away that the gateway has not taken, so a second restart still knows it,
// and the mark that the gateway took `paired`.
func runState(path string) *state {
	away := lastSaved(path)
	before, _ := readState(path)
	st := newState(path)
	st.now.Announced = before.Announced
	if !away.IsZero() {
		st.away(away)
	}
	return st
}

// run makes the relay and the client of a paired device, and connects it.
func (f *fleet) run(d *device, st *state) {
	ctx, cancel := context.WithCancel(f.ctx)
	r := f.relayFor(ctx, d, st)
	r.jid = d.self.ID.String()
	client := f.newClient(d.self, f.quiet, r.onEvent)
	r.device = client
	d.cancel, d.client, d.relay = cancel, client, r
	go safely(f.log, func() {
		if err := client.Connect(); err != nil {
			st.failed("whatsapp_connect")
			f.log.Print("WhatsApp did not answer a device")
		}
	})
}

func (f *fleet) relayFor(ctx context.Context, d *device, st *state) *relay {
	stopped, err := d.store.stoppedGroups(ctx)
	if err != nil {
		stopped = map[string]bool{}
	}
	st.stoppedGroups(len(stopped))
	self := d.self
	r := &relay{
		ctx: ctx, org: d.org, gateway: f.gateway, store: d.store, state: st, log: f.log,
		stopped: stopped, pause: f.pause, awayFrom: lastAway(st),
		nameOf: func() string { return self.PushName },
		mine: func() []types.JID {
			if self.ID == nil {
				return nil
			}
			return []types.JID{*self.ID, self.LID}
		},
	}
	r.direct.on.Store(d.store.isDirectOn(ctx))
	r.onConnected = func() {
		d.mu.Lock()
		if d.phase == phaseQR || d.phase == phaseLinking {
			d.phase, d.qr = phaseRunning, ""
		}
		d.mu.Unlock()
	}
	r.end = func(why string) { go safely(f.log, func() { f.endDevice(d, why) }) }
	return r
}

func lastAway(st *state) time.Time {
	st.mu.Lock()
	defer st.mu.Unlock()
	at, err := time.Parse(time.RFC3339, st.now.AwaySince)
	if err != nil {
		return time.Time{}
	}
	return at
}

// halt stops the goroutines and the client of one device, and closes its
// store. It touches no other device.
func (d *device) halt() {
	d.mu.Lock()
	cancel, client, s, r := d.cancel, d.client, d.store, d.relay
	d.cancel, d.client, d.store = nil, nil, nil
	d.qr = ""
	d.mu.Unlock()
	if cancel != nil {
		cancel()
	}
	if client != nil {
		client.Disconnect()
	}
	if r != nil {
		r.state.connected(false)
	}
	if s != nil {
		_ = s.Close()
	}
}

// endDevice stops one device that WhatsApp ended. After a logout or a ban, the
// store goes and a mark stays, so /v2/status says why until a new pairing.
func (f *fleet) endDevice(d *device, why string) {
	f.mu.Lock()
	if f.devices[d.org] != d {
		f.mu.Unlock()
		return
	}
	d.mu.Lock()
	switch d.phase {
	case phaseEnded, phaseStopped, phaseRemoving:
		d.mu.Unlock()
		f.mu.Unlock()
		return
	case phaseQR:
		// No device is paired yet, so the pairing ends and nothing stays.
		d.mu.Unlock()
		f.mu.Unlock()
		f.dropPairing(d)
		return
	}
	jid := ""
	if d.relay != nil {
		jid = d.relay.deviceJID()
	}
	r := d.relay
	d.mu.Unlock()
	d.halt()
	d.mu.Lock()
	if why == "logged_out" || why == "banned" {
		removeStore(d.dir)
		d.phase, d.ended = phaseEnded, why
		if r != nil {
			r.state.end(why)
		}
	} else {
		d.phase = phaseStopped
	}
	d.mu.Unlock()
	f.mu.Unlock()
	f.log.Print("a device stopped: ", why)
	if jid != "" {
		f.tell(d.org, deviceEvent{Device: jid, Event: why})
	}
}

// tell sends one wa-event of an end. No message waits for it, so it tries a
// few times in the background.
func (f *fleet) tell(org string, evt deviceEvent) {
	go safely(f.log, func() {
		for try := range tellTries {
			if answer, _ := f.gateway.post(f.ctx, eventPath, org, evt); answer != notTaken {
				return
			}
			select {
			case <-f.ctx.Done():
				return
			case <-time.After(f.pause(try)):
			}
		}
	})
}

// shutdown stops each device at the end of the process.
func (f *fleet) shutdown() {
	f.mu.Lock()
	all := make([]*device, 0, len(f.devices))
	for _, d := range f.devices {
		all = append(all, d)
	}
	f.mu.Unlock()
	for _, d := range all {
		d.halt()
	}
}

// saveAll writes the state file of each device, so a restart knows the last
// time that the service was there.
func (f *fleet) saveAll() {
	f.mu.Lock()
	defer f.mu.Unlock()
	for _, d := range f.devices {
		d.mu.Lock()
		r, p := d.relay, d.phase
		d.mu.Unlock()
		if r != nil && p != phaseEnded {
			r.state.save()
		}
	}
}

// count is the number of devices that hold a store: each one but a mark.
func (f *fleet) count() int {
	n := 0
	for _, d := range f.devices {
		d.mu.Lock()
		if d.phase != phaseEnded {
			n++
		}
		d.mu.Unlock()
	}
	return n
}

// ── The answers of the control address (rule 12) ─────────────────────────

type statusBody struct {
	State       string `json:"state"`
	QR          string `json:"qr,omitempty"`
	QRExpiresAt string `json:"qr_expires_at,omitempty"`
	Name        string `json:"name,omitempty"`
	Device      string `json:"device,omitempty"`
}

type errorBody struct {
	Error string `json:"error"`
}

type groupsBody struct {
	Groups []groupItem `json:"groups"`
}

type groupItem struct {
	ID    string `json:"id"`
	Title string `json:"title"`
	Size  int    `json:"size"`
}

const maxGroups = 2000 // contract/v2/groups.schema.json

// pair starts a pairing for one org. A second call while one runs gives the
// same pairing.
func (f *fleet) pair(org string) (int, any) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if d := f.devices[org]; d != nil {
		d.mu.Lock()
		p := d.phase
		d.mu.Unlock()
		switch p {
		case phaseQR, phaseLinking:
			return http.StatusOK, statusBody{State: "pairing"}
		case phaseRunning, phaseStopped, phaseRemoving:
			// While a logout removes the folder, the client tries again later.
			return http.StatusConflict, errorBody{Error: "exists"}
		}
		// A mark of a logout or a ban: a new pairing replaces it.
		delete(f.devices, org)
	}
	if f.count() >= f.cfg.maxDevices {
		return http.StatusTooManyRequests, errorBody{Error: "full"}
	}
	d, err := f.newPairing(org)
	if err != nil {
		f.log.Print("a pairing did not start: ", err)
		return http.StatusServiceUnavailable, statusBody{State: "none"}
	}
	f.devices[org] = d
	return http.StatusOK, statusBody{State: "pairing"}
}

var errPairing = errors.New("the pairing did not start")

// newPairing makes the folder and the store of a new device, and starts the
// codes. The caller holds the lock of the map.
func (f *fleet) newPairing(org string) (*device, error) {
	dir := f.folder(org)
	if _, err := os.Stat(storePath(dir)); err == nil {
		// A store that the start did not open. It is never deleted: it moves
		// aside, and the start skips a folder whose name starts with a dot.
		aside := filepath.Join(f.cfg.stateDir, devicesDir, ".refused-"+org+"-"+strconv.FormatInt(f.now().Unix(), 10))
		if err := os.Rename(dir, aside); err != nil {
			return nil, errPairing
		}
		_ = os.Chmod(aside, 0o700)
		f.log.Print("a device folder that did not open moved aside")
	} else {
		_ = os.RemoveAll(dir) // a mark of a logout or a ban, or an empty folder
	}
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, errPairing
	}
	s, err := openDeviceStore(f.ctx, storePath(dir), org, f.cfg.storeKey, true, f.quiet)
	if err != nil {
		_ = os.RemoveAll(dir)
		return nil, err
	}
	d := &device{org: org, dir: dir, phase: phaseQR, store: s, self: s.NewDevice()}
	ctx, cancel := context.WithCancel(f.ctx)
	st := newState(statePath(dir))
	st.save()
	r := f.relayFor(ctx, d, st)
	client := f.newClient(d.self, f.quiet, r.onEvent)
	r.device = client
	d.cancel, d.client, d.relay = cancel, client, r
	steps, err := startPairing(ctx, client)
	if err != nil {
		d.halt()
		_ = os.RemoveAll(dir)
		return nil, errPairing
	}
	go safely(f.log, func() { f.watchPairing(d, steps) })
	go safely(f.log, func() {
		if client.Connect() != nil {
			f.dropPairing(d)
		}
	})
	return d, nil
}

// watchPairing keeps the newest code, and ends the pairing that does not
// succeed. A code is never logged.
func (f *fleet) watchPairing(d *device, steps <-chan qrStep) {
	for step := range steps {
		d.mu.Lock()
		if step.end == "" {
			d.qr, d.qrUntil = step.code, f.now().Add(step.lasts)
			d.mu.Unlock()
			continue
		}
		d.qr = ""
		if step.end == pairSuccess && d.phase == phaseQR {
			d.phase = phaseLinking
		}
		ok := d.phase != phaseQR
		d.mu.Unlock()
		if !ok {
			f.log.Print("a pairing ended: ", clean(step.end, 40))
			f.dropPairing(d)
		}
		return
	}
	f.dropPairing(d) // the steps ended with the context
}

// dropPairing ends a pairing that has no paired device, and deletes its folder.
func (f *fleet) dropPairing(d *device) {
	f.mu.Lock()
	defer f.mu.Unlock()
	d.mu.Lock()
	mine := f.devices[d.org] == d && d.phase == phaseQR
	d.mu.Unlock()
	if !mine {
		return
	}
	delete(f.devices, d.org)
	d.halt()
	_ = os.RemoveAll(d.dir)
}

// status is the state of the device of one org. The QR goes only while a
// code runs.
func (f *fleet) status(org string) (int, any) {
	f.mu.Lock()
	d := f.devices[org]
	f.mu.Unlock()
	if d == nil {
		return http.StatusOK, statusBody{State: "none"}
	}
	d.mu.Lock()
	defer d.mu.Unlock()
	out := statusBody{}
	switch d.phase {
	case phaseQR, phaseLinking:
		out.State = "pairing"
		if d.qr != "" && d.phase == phaseQR {
			out.QR, out.QRExpiresAt = d.qr, d.qrUntil.UTC().Format(time.RFC3339)
		}
		return http.StatusOK, out
	case phaseEnded:
		return http.StatusOK, statusBody{State: d.ended}
	case phaseRemoving:
		return http.StatusOK, statusBody{State: "none"}
	}
	out.State = "disconnected"
	if d.relay != nil {
		if d.phase == phaseRunning && d.relay.state.isConnected() {
			out.State = "connected"
		}
		out.Device = d.relay.deviceJID()
		d.relay.who.Lock()
		out.Name = d.relay.name
		d.relay.who.Unlock()
	}
	return http.StatusOK, out
}

// joined asks WhatsApp for the groups of the device of one org, and gives the
// ids of that device. False: the org has no connected device, or no answer came.
func (f *fleet) joined(ctx context.Context, org string) ([]*types.GroupInfo, []types.JID, bool) {
	f.mu.Lock()
	d := f.devices[org]
	f.mu.Unlock()
	if d == nil {
		return nil, nil, false
	}
	d.mu.Lock()
	client, r, p := d.client, d.relay, d.phase
	d.mu.Unlock()
	if p != phaseRunning || client == nil || r == nil || !r.state.isConnected() {
		return nil, nil, false
	}
	all, err := client.GetJoinedGroups(ctx)
	if err != nil {
		return nil, nil, false
	}
	var mine []types.JID
	if r.mine != nil {
		mine = r.mine()
	}
	return all, mine, true
}

// groups lists the groups of the connected device of one org. The titles go
// only into the sealed answer.
func (f *fleet) groups(ctx context.Context, org string) (int, any) {
	all, _, ok := f.joined(ctx, org)
	if !ok {
		return http.StatusConflict, errorBody{Error: "not_connected"}
	}
	out := groupsBody{Groups: []groupItem{}}
	for _, g := range all {
		if len(out.Groups) == maxGroups {
			break
		}
		out.Groups = append(out.Groups, groupItem{
			ID: g.JID.String(), Title: clean(g.Name, maxLabel), Size: max(g.ParticipantCount, len(g.Participants)),
		})
	}
	return http.StatusOK, out
}

// cancel ends a pairing that runs. It changes no paired device.
func (f *fleet) cancel(org string) (int, any) {
	f.mu.Lock()
	d := f.devices[org]
	f.mu.Unlock()
	if d == nil {
		return http.StatusOK, statusBody{State: "none"}
	}
	d.mu.Lock()
	p := d.phase
	d.mu.Unlock()
	switch p {
	case phaseQR:
		f.dropPairing(d)
	case phaseLinking:
		// The phone scanned the code already, so the device is paired: it
		// goes as a logout goes.
		return f.logout(org)
	default:
		return f.status(org)
	}
	return http.StatusOK, statusBody{State: "none"}
}

// logout logs the device of one org out at WhatsApp, stops it and deletes its
// folder. With no answer of WhatsApp, the folder goes all the same.
func (f *fleet) logout(org string) (int, any) {
	f.mu.Lock()
	d := f.devices[org]
	if d == nil {
		f.mu.Unlock()
		return http.StatusOK, statusBody{State: "none"}
	}
	// The entry stays until the folder is gone, so a pairing of the same org
	// cannot start in a folder that this logout deletes.
	d.mu.Lock()
	client, p := d.client, d.phase
	if p == phaseRemoving {
		d.mu.Unlock()
		f.mu.Unlock()
		return http.StatusOK, statusBody{State: "none"}
	}
	d.phase = phaseRemoving
	d.mu.Unlock()
	f.mu.Unlock()
	if client != nil && (p == phaseRunning || p == phaseLinking) {
		ctx, cancel := context.WithTimeout(f.ctx, logoutWait)
		if client.Logout(ctx) != nil {
			f.log.Print("WhatsApp did not take a logout. The store goes all the same")
		}
		cancel()
	}
	d.halt()
	_ = os.RemoveAll(d.dir)
	f.mu.Lock()
	if f.devices[org] == d {
		delete(f.devices, org)
	}
	f.mu.Unlock()
	return http.StatusOK, statusBody{State: "none"}
}
