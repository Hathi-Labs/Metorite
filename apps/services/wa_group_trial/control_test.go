package main

import (
	"bytes"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"strconv"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
)

// controlBench is the control address of a test fleet, and a client that
// calls it as the gateway does.
type controlBench struct {
	*testFleet
	server *httptest.Server
	ctl    *control
	keys   *keys
}

func newControlBench(t *testing.T, d *door, maxDevices int) *controlBench {
	t.Helper()
	b := &controlBench{testFleet: newTestFleet(t, d.URL, maxDevices), keys: testKeys(t)}
	b.serve(t)
	return b
}

// serve opens the control address of the fleet.
func (c *controlBench) serve(t *testing.T) {
	t.Helper()
	c.ctl = &control{keys: c.keys, fleet: c.fleet, log: c.log, now: time.Now}
	c.server = httptest.NewServer(c.ctl)
	t.Cleanup(c.server.Close)
}

type reply struct {
	status int
	body   map[string]any
	header http.Header
}

// call seals and signs one call, and opens the answer. It fails the test on
// an answer that is not signed for this request.
func (c *controlBench) call(t *testing.T, path, org string) reply {
	t.Helper()
	return c.callWith(t, path, org, "{}")
}

func (c *controlBench) callWith(t *testing.T, path, org, body string) reply {
	t.Helper()
	at := time.Now().Unix()
	aad := requestText(at, path, org)
	env, err := c.keys.sealBody([]byte(body), aad)
	if err != nil {
		t.Fatal(err)
	}
	signature := c.keys.signRequest(aad, env)
	return c.send(t, path, strconv.FormatInt(at, 10), org, signature, env)
}

func (c *controlBench) send(t *testing.T, path, at, org, signature string, env []byte) reply {
	t.Helper()
	req, err := http.NewRequest(http.MethodPost, c.server.URL+path, bytes.NewReader(env))
	if err != nil {
		t.Fatal(err)
	}
	req.Header.Set("X-Metorite-Time", at)
	req.Header.Set("X-Metorite-Org", org)
	req.Header.Set("X-Metorite-Signature", signature)
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	raw, _ := io.ReadAll(res.Body)
	out := reply{status: res.StatusCode, header: res.Header}
	if res.StatusCode == http.StatusUnauthorized || res.StatusCode == http.StatusForbidden {
		return out
	}
	text := answerText(res.StatusCode, signature)
	if res.Header.Get("X-Metorite-Answer") != c.keys.signText(text) {
		t.Fatalf("%s: the answer is not signed for this request", path)
	}
	plain, err := c.keys.openBody(raw, text)
	if err != nil {
		t.Fatalf("%s: the answer does not open", path)
	}
	if err := json.Unmarshal(plain, &out.body); err != nil {
		t.Fatal(err)
	}
	return out
}

func TestTheControlAddressIsLoopbackOnly(t *testing.T) {
	for _, address := range []string{"0.0.0.0:0", "[::]:0", "192.0.2.1:0", "localhost:0", ":0"} {
		if l, err := listenControl(address); err == nil {
			_ = l.Close()
			t.Errorf("%s opened", address)
		}
	}
	l, err := listenControl("127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	_ = l.Close()
	// A peer that is not loopback gets a 403, with no answer header.
	b := newControlBench(t, newDoor(t, 200), 20)
	req := httptest.NewRequest(http.MethodPost, pathStatus, strings.NewReader("{}"))
	req.RemoteAddr = "192.0.2.7:40000"
	w := httptest.NewRecorder()
	b.ctl.ServeHTTP(w, req)
	if w.Code != http.StatusForbidden || w.Header().Get("X-Metorite-Answer") != "" {
		t.Errorf("got %d", w.Code)
	}
}

// Rule 7: a bad time, signature or envelope gets a 401 with no answer header.
func TestABadRequestGets401(t *testing.T) {
	b := newControlBench(t, newDoor(t, 200), 20)
	now := time.Now().Unix()
	good := func(at int64, path, org, plain string) (string, []byte) {
		env, _ := b.keys.sealBody([]byte(plain), requestText(at, path, org))
		return b.keys.signRequest(requestText(at, path, org), env), env
	}
	for name, try := range map[string]func() reply{
		"no signature": func() reply {
			_, env := good(now, pathPair, testOrg, "{}")
			return b.send(t, pathPair, strconv.FormatInt(now, 10), testOrg, "", env)
		},
		"an old time": func() reply {
			sig, env := good(now-301, pathPair, testOrg, "{}")
			return b.send(t, pathPair, strconv.FormatInt(now-301, 10), testOrg, sig, env)
		},
		"the header of another org": func() reply {
			sig, env := good(now, pathPair, testOrg, "{}")
			return b.send(t, pathPair, strconv.FormatInt(now, 10), otherOrg, sig, env)
		},
		"a signature for another path": func() reply {
			sig, env := good(now, pathStatus, testOrg, "{}")
			return b.send(t, pathLogout, strconv.FormatInt(now, 10), testOrg, sig, env)
		},
		"a body that names an org": func() reply {
			sig, env := good(now, pathPair, testOrg, `{"org":"`+otherOrg+`"}`)
			return b.send(t, pathPair, strconv.FormatInt(now, 10), testOrg, sig, env)
		},
		"a plain body": func() reply {
			sig := b.keys.signRequest(requestText(now, pathPair, testOrg), []byte("{}"))
			return b.send(t, pathPair, strconv.FormatInt(now, 10), testOrg, sig, []byte("{}"))
		},
		"another key": func() reply {
			other, _ := newKeys("another-key-another-key-another-k")
			env, _ := other.sealBody([]byte("{}"), requestText(now, pathPair, testOrg))
			sig := other.signRequest(requestText(now, pathPair, testOrg), env)
			return b.send(t, pathPair, strconv.FormatInt(now, 10), testOrg, sig, env)
		},
	} {
		if got := try(); got.status != http.StatusUnauthorized || got.header.Get("X-Metorite-Answer") != "" {
			t.Errorf("%s: %d", name, got.status)
		}
	}
	if b.state(testOrg) != "none" {
		t.Error("a refused call started a pairing")
	}
}

// The calls of the gateway, in the vectors: the answer is the same bytes.
func TestTheVectorsOfTheControlAddress(t *testing.T) {
	v := loadVectors(t)
	for _, name := range []string{"pair", "pair past the cap", "cancel", "logout"} {
		t.Run(name, func(t *testing.T) {
			c := v.find(t, name)
			b := newControlBench(t, newDoor(t, 200), 1)
			if name == "pair past the cap" {
				seedDevice(t, b.cfg.stateDir, otherOrg, "15550000002")
				b.load()
			}
			b.ctl.now = func() time.Time { return time.Unix(c.Time, 0) }
			got := b.send(t, c.Path, strconv.FormatInt(c.Time, 10), c.Org, c.Signature, []byte(c.Envelope))
			raw, _ := json.Marshal(got.body)
			if got.status != c.AnswerStatus || got.header.Get("X-Metorite-Answer") != c.AnswerSignature || string(raw) != c.AnswerPlaintext {
				t.Errorf("got %d %s", got.status, raw)
			}
		})
	}
}

// Done-when 2: a pairing for org A makes a device for org A only. A second
// call gives the same pairing. The QR lives in memory only, and it dies with
// a success, a cancel or a time-out.
func TestThePairingOfOneOrg(t *testing.T) {
	const code = "2@CANARY-QR-CODE"
	d := newDoor(t, 200)
	b := newControlBench(t, d, 20)
	qr := func(org string) {
		b.fake(t, org).codes <- whatsmeow.QRChannelItem{Event: whatsmeow.QRChannelEventCode, Code: code, Timeout: time.Minute}
		eventually(t, "the code", func() bool { return b.call(t, pathStatus, org).body["qr"] == code })
	}
	for _, path := range []string{pathPair, pathPair} {
		if got := b.call(t, path, testOrg); got.status != 200 || got.body["state"] != "pairing" {
			t.Fatalf("%s: %d %v", path, got.status, got.body)
		}
	}
	first := b.device(t, testOrg)
	if b.state(otherOrg) != "none" || len(b.devices) != 1 {
		t.Error("a pairing of A made a device for another org")
	}
	qr(testOrg)
	got := b.call(t, pathStatus, testOrg)
	if at, err := time.Parse(time.RFC3339, got.body["qr_expires_at"].(string)); err != nil || time.Until(at) > time.Minute+time.Second {
		t.Errorf("qr_expires_at %v", got.body)
	}
	if b.device(t, testOrg) != first {
		t.Error("the second call made a second pairing")
	}
	if got := b.call(t, pathGroups, testOrg); got.status != http.StatusConflict || got.body["error"] != "not_connected" {
		t.Errorf("groups while pairing: %d %v", got.status, got.body)
	}

	// A cancel ends it, and the folder goes.
	if got := b.call(t, pathCancel, testOrg); got.status != 200 || got.body["state"] != "none" {
		t.Errorf("cancel: %v", got.body)
	}
	if _, err := os.Stat(b.folder(testOrg)); !os.IsNotExist(err) || b.state(testOrg) != "none" {
		t.Error("a cancelled pairing left its folder")
	}

	// An end of the link while a code runs ends the pairing, and nothing stays.
	b.call(t, pathPair, testOrg)
	b.on(t, testOrg, &events.ClientOutdated{})
	eventually(t, "the end of the pairing", func() bool { return b.state(testOrg) == "none" })
	if _, err := os.Stat(b.folder(testOrg)); !os.IsNotExist(err) {
		t.Error("an ended pairing left its folder")
	}

	// A time-out ends it too.
	b.call(t, pathPair, testOrg)
	qr(testOrg)
	b.fake(t, testOrg).codes <- whatsmeow.QRChannelTimeout
	eventually(t, "the end of the pairing", func() bool { return b.state(testOrg) == "none" })

	// A success: the QR goes, `paired` and `connected` reach the gateway.
	b.call(t, pathPair, testOrg)
	qr(testOrg)
	dev := b.device(t, testOrg)
	b.fake(t, testOrg).codes <- whatsmeow.QRChannelSuccess
	eventually(t, "the link", func() bool {
		dev.mu.Lock()
		defer dev.mu.Unlock()
		return dev.phase == phaseLinking
	})
	if got := b.call(t, pathStatus, testOrg); got.body["state"] != "pairing" || got.body["qr"] != nil {
		t.Errorf("after the scan: %v", got.body)
	}
	jid := types.NewJID("15550000001", types.DefaultUserServer)
	jid.Device = 12
	dev.self.ID = &jid // whatsmeow saves the new device here
	b.on(t, testOrg, &events.PairSuccess{ID: jid})
	b.on(t, testOrg, &events.Connected{})
	got = b.call(t, pathStatus, testOrg)
	if got.body["state"] != "connected" || got.body["device"] != testOwnID || got.body["qr"] != nil {
		t.Errorf("connected: %v", got.body)
	}
	eventually(t, "paired and connected", func() bool {
		heard := d.heard()
		return len(heard) >= 2 && heard[0].Event == "paired" && heard[len(heard)-1].Event == "connected"
	})
	if got := b.call(t, pathPair, testOrg); got.status != http.StatusConflict || got.body["error"] != "exists" {
		t.Errorf("a pairing beside a device: %d %v", got.status, got.body)
	}

	// The groups of the number, only in the sealed answer.
	b.fake(t, testOrg).groups = fakeGroups()
	got = b.call(t, pathGroups, testOrg)
	groups, _ := got.body["groups"].([]any)
	if got.status != 200 || len(groups) != 2 || groups[0].(map[string]any)["title"] != "CANARY-title" ||
		groups[0].(map[string]any)["size"] != 3.0 || groups[1].(map[string]any)["size"] != 12.0 {
		t.Errorf("groups: %d %v", got.status, got.body)
	}

	// A logout logs out at WhatsApp, and deletes the folder.
	fake := b.fake(t, testOrg)
	if got := b.call(t, pathLogout, testOrg); got.status != 200 || got.body["state"] != "none" {
		t.Errorf("logout: %v", got.body)
	}
	if !strings.Contains(fake.did(), "logout") || !strings.Contains(fake.did(), "disconnect") {
		t.Errorf("the device did %q", fake.did())
	}
	if _, err := os.Stat(b.folder(testOrg)); !os.IsNotExist(err) || b.state(testOrg) != "none" {
		t.Error("the logout left the folder")
	}
	for _, secret := range []string{code, "CANARY", "15550000001"} {
		if strings.Contains(b.out.String(), secret) {
			t.Errorf("the log holds %q:\n%s", secret, b.out)
		}
	}
}

// Done-when 7: the cap holds. A mark of a logout does not count.
func TestTheCapHolds(t *testing.T) {
	b := newControlBench(t, newDoor(t, 200), 2)
	third := "00000000-0000-4000-8000-000000000ccc"
	for _, org := range []string{testOrg, otherOrg} {
		if got := b.call(t, pathPair, org); got.status != 200 {
			t.Fatalf("%s: %d", org, got.status)
		}
	}
	if got := b.call(t, pathPair, third); got.status != http.StatusTooManyRequests || got.body["error"] != "full" {
		t.Errorf("past the cap: %d %v", got.status, got.body)
	}
	if b.state(third) != "none" {
		t.Error("a device past the cap exists")
	}
	b.call(t, pathCancel, otherOrg)
	if got := b.call(t, pathPair, third); got.status != 200 {
		t.Errorf("after a cancel: %d", got.status)
	}
}

// The control address logs no value of a refused call.
func TestTheControlLogIsQuiet(t *testing.T) {
	out := &syncBuffer{}
	b := newControlBench(t, newDoor(t, 200), 20)
	b.ctl.log = log.New(out, "", 0)
	b.send(t, pathPair, "1", testOrg, "sha256=CANARY", []byte("CANARY"))
	if strings.Contains(out.String(), "CANARY") || strings.Contains(out.String(), testOrg) || !strings.Contains(out.String(), "refused") {
		t.Errorf("log %q", out)
	}
}
