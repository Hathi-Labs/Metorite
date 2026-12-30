package main

import (
	"bytes"
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	signalLog "go.mau.fi/libsignal/logger"
	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/proto/waCommon"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	"google.golang.org/protobuf/proto"
)

// fakeDevice stands in for WhatsApp.
type fakeDevice struct {
	mu           sync.Mutex
	calls        []string
	groups       []*types.GroupInfo
	groupsErr    error
	groupsAsked  int
	codes        chan whatsmeow.QRChannelItem
	secret       *waE2E.Message
	afterConnect func()
	logoutErr    error
	logoutGate   chan struct{} // a logout waits for it when it is set
	download     func(ctx context.Context, file whatsmeow.DownloadableMessage) ([]byte, error)
	send         func(ctx context.Context, to types.JID, m *waE2E.Message, extra []whatsmeow.SendRequestExtra) (whatsmeow.SendResponse, error)
}

func (f *fakeDevice) note(call string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.calls = append(f.calls, call)
}

func (f *fakeDevice) did() string {
	f.mu.Lock()
	defer f.mu.Unlock()
	return strings.Join(f.calls, " ")
}

func (f *fakeDevice) Connect() error {
	f.note("connect")
	if f.afterConnect != nil {
		f.afterConnect()
	}
	return nil
}

func (f *fakeDevice) Disconnect() { f.note("disconnect") }

func (f *fakeDevice) Logout(context.Context) error {
	f.note("logout")
	f.mu.Lock()
	gate := f.logoutGate
	f.mu.Unlock()
	if gate != nil {
		<-gate
	}
	return f.logoutErr
}

func (f *fakeDevice) GetQRChannel(context.Context) (<-chan whatsmeow.QRChannelItem, error) {
	return f.codes, nil
}

func (f *fakeDevice) GetJoinedGroups(context.Context) ([]*types.GroupInfo, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.groupsAsked++
	return f.groups, f.groupsErr
}

func (f *fakeDevice) Download(ctx context.Context, file whatsmeow.DownloadableMessage) ([]byte, error) {
	f.note("download")
	if f.download == nil {
		return nil, errors.New("no file")
	}
	return f.download(ctx, file)
}

func (f *fakeDevice) SendMessage(ctx context.Context, to types.JID, m *waE2E.Message, extra ...whatsmeow.SendRequestExtra) (whatsmeow.SendResponse, error) {
	f.note("send")
	f.mu.Lock()
	send := f.send
	f.mu.Unlock()
	if send == nil {
		return whatsmeow.SendResponse{}, errors.New("no send")
	}
	return send(ctx, to, m, extra)
}

func (f *fakeDevice) DecryptSecretEncryptedMessage(context.Context, *events.Message) (*waE2E.Message, error) {
	if f.secret == nil {
		return nil, errors.New("no key")
	}
	return f.secret, nil
}

// door is a fake gateway of version 2. It opens each request as the gateway
// does, and answers an ingest with the status `answer` and an event with the
// status `eventAnswer`. Each answer is sealed and signed.
type door struct {
	*httptest.Server
	answer      atomic.Int64
	eventAnswer atomic.Int64
	mu          sync.Mutex
	taken       []batch
	orgs        []string // the org header of each ingest, in order
	events      []deviceEvent
	eventOrgs   []string
	refused     map[string]int // an ingest of this org gets this status
	ask         []string       // the ids of `voice` in each answer to an ingest
	askFiles    []string       // the ids of `files` in each answer to an ingest
	files       []fileBody
	gone        []string // the ids of `stored` in each answer to an ingest
	voices      []voiceBody
	voiceOrgs   []string
	directs     []directBody
	directOrgs  []string
	person      string        // the answer of the direct door. Empty is `linked`
	directGives int           // the status of the direct door. Zero is 200
	directGate  chan struct{} // the direct door waits for it when it is set
	voiceAnswer int           // the status of the voice path. Zero is 200
	voiceGate   chan struct{} // the voice path waits for it when it is set
}

// refuse makes the door answer each ingest of one org with one status.
func (d *door) refuse(org string, status int) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if d.refused == nil {
		d.refused = map[string]int{}
	}
	d.refused[org] = status
}

func newDoor(t *testing.T, answer int) *door {
	t.Helper()
	k := testKeys(t)
	d := &door{}
	d.answer.Store(int64(answer))
	d.eventAnswer.Store(200)
	d.Server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		raw, _ := io.ReadAll(req.Body)
		org, signature := req.Header.Get("X-Metorite-Org"), req.Header.Get("X-Metorite-Signature")
		plain, err := k.checkRequest(time.Now(), req.Header.Get("X-Metorite-Time"), req.URL.Path, org, signature, raw)
		if err != nil {
			t.Errorf("the door did not open a request: %v", err)
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		status := int(d.answer.Load())
		said := stored{Stored: []string{}}
		var gate chan struct{}
		var direct *directAnswer
		d.mu.Lock()
		switch req.URL.Path {
		case ingestPath:
			var b batch
			if err := json.Unmarshal(plain, &b); err != nil {
				t.Error(err)
			}
			d.taken, d.orgs = append(d.taken, b), append(d.orgs, org)
			if refused, ok := d.refused[org]; ok {
				status = refused
			}
			said.Stored, said.Voice = append(said.Stored, d.gone...), d.ask
			said.Files = d.askFiles
		case directPath:
			var one directBody
			if err := json.Unmarshal(plain, &one); err != nil {
				t.Error(err)
			}
			d.directs, d.directOrgs = append(d.directs, one), append(d.directOrgs, org)
			direct = &directAnswer{Person: cmp.Or(d.person, "linked")}
			status, gate = cmp.Or(d.directGives, 200), d.directGate
		case voicePath:
			var v voiceBody
			if err := json.Unmarshal(plain, &v); err != nil {
				t.Error(err)
			}
			d.voices, d.voiceOrgs = append(d.voices, v), append(d.voiceOrgs, org)
			status, gate = max(d.voiceAnswer, 200), d.voiceGate
		case filePath:
			var f fileBody
			if err := json.Unmarshal(plain, &f); err != nil {
				t.Error(err)
			}
			d.files, status = append(d.files, f), 200
		case eventPath:
			var e deviceEvent
			if err := json.Unmarshal(plain, &e); err != nil {
				t.Error(err)
			}
			d.events, d.eventOrgs = append(d.events, e), append(d.eventOrgs, org)
			status = int(d.eventAnswer.Load())
		default:
			t.Errorf("the door got %s", req.URL.Path)
		}
		d.mu.Unlock()
		if gate != nil {
			<-gate
		}
		text := answerText(status, signature)
		answer, _ := json.Marshal(said)
		if direct != nil {
			answer, _ = json.Marshal(direct)
		}
		env, err := k.sealBody(answer, text)
		if err != nil {
			t.Error(err)
		}
		w.Header().Set("X-Metorite-Answer", k.signText(text))
		w.WriteHeader(status)
		_, _ = w.Write(env)
	}))
	t.Cleanup(d.Close)
	return d
}

func (d *door) got() []batch {
	d.mu.Lock()
	defer d.mu.Unlock()
	return slices.Clone(d.taken)
}

func (d *door) heard() []deviceEvent {
	d.mu.Lock()
	defer d.mu.Unlock()
	return slices.Clone(d.events)
}

func testKeys(t *testing.T) *keys {
	t.Helper()
	k, err := newKeys(testSecret)
	if err != nil {
		t.Fatal(err)
	}
	return k
}

const (
	testOrg   = "00000000-0000-4000-8000-000000000aaa"
	otherOrg  = "00000000-0000-4000-8000-000000000bbb"
	testOwnID = "15550000001:12@s.whatsapp.net"
)

type syncBuffer struct {
	mu  sync.Mutex
	buf bytes.Buffer
}

func (b *syncBuffer) Write(p []byte) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.buf.Write(p)
}

func (b *syncBuffer) String() string {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.buf.String()
}

// bench is the relay of one paired device, with a fake WhatsApp, a fake
// gateway and a real store.
type bench struct {
	*relay
	device *fakeDevice
	out    *syncBuffer
	ended  chan string
}

func newBench(t *testing.T, gatewayURL string) *bench {
	t.Helper()
	dir := t.TempDir()
	ctx, cancel := context.WithCancel(context.Background())
	b := &bench{device: &fakeDevice{}, out: &syncBuffer{}, ended: make(chan string, 8)}
	b.relay = &relay{
		ctx: ctx, org: testOrg, jid: testOwnID, device: b.device, gateway: testGateway(t, gatewayURL),
		store: testStore(t, filepath.Join(dir, storeFile), testKey),
		state: newState(filepath.Join(dir, stateFile)), log: log.New(b.out, "", 0),
		end: func(why string) { b.ended <- why }, stopped: map[string]bool{},
		pause: func(int) time.Duration { return time.Millisecond },
	}
	t.Cleanup(cancel)
	return b
}

// stay keeps the service away from WhatsApp for the rest of the test.
func (b *bench) stay() { b.pause = func(int) time.Duration { return time.Hour } }

func (b *bench) counts() stateFields {
	b.state.mu.Lock()
	defer b.state.mu.Unlock()
	return b.state.now
}

func eventually(t *testing.T, what string, is func() bool) {
	t.Helper()
	for range 1000 {
		if is() {
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatalf("never happened: %s", what)
}

func TestAFailedDeliveryIsNotAcknowledged(t *testing.T) {
	for status, acknowledged := range map[int]bool{
		200: true, 404: true,
		204: false, 400: false, 401: false, 403: false, 422: false, 500: false, 503: false,
	} {
		t.Run(strconv.Itoa(status), func(t *testing.T) {
			b := newBench(t, newDoor(t, status).URL)
			b.stay()
			if got := b.onEvent(groupEvent(textOf("hello"))); got != acknowledged {
				t.Errorf("acknowledged: %v", got)
			}
		})
	}
	t.Run("no answer", func(t *testing.T) {
		d := newDoor(t, 200)
		d.Close()
		b := newBench(t, d.URL)
		b.stay()
		if b.onEvent(groupEvent(textOf("hello"))) {
			t.Error("acknowledged a message that nobody took")
		}
	})
}

func TestTheServiceLeavesWhatsAppUntilTheGatewayAnswers(t *testing.T) {
	d := newDoor(t, 503)
	b := newBench(t, d.URL)
	var tries []int
	open := make(chan struct{})
	b.pause = func(try int) time.Duration {
		tries = append(tries, try)
		if try == 3 {
			<-open
			d.answer.Store(200)
		}
		return time.Millisecond
	}
	if b.onEvent(groupEvent(textOf("one"))) {
		t.Fatal("acknowledged the first message")
	}
	eventually(t, "three more tries", func() bool { return len(d.got()) == 4 })
	// While it waits, a second message is kept too, and goes nowhere yet.
	if b.onEvent(groupEvent(textOf("two"))) || len(d.got()) != 4 {
		t.Error("the second message passed the one that waits")
	}
	if b.device.did() != "disconnect" {
		t.Errorf("the device did %q", b.device.did())
	}
	close(open)
	eventually(t, "the return to WhatsApp", func() bool { return b.device.did() == "disconnect connect" })
	got := d.got()
	if len(got) != 6 || got[4].Messages[0].Body != "one" || got[5].Messages[0].Body != "two" {
		t.Fatalf("the gateway got %+v", got)
	}
	if !slices.Equal(tries, []int{0, 1, 2, 3}) {
		t.Errorf("the pauses were %v", tries)
	}
	// WhatsApp sends it again, and now it passes.
	if !b.onEvent(groupEvent(textOf("one"))) {
		t.Error("the message did not pass after the wait")
	}
}

func TestA404EndsTheWait(t *testing.T) {
	d := newDoor(t, 500)
	b := newBench(t, d.URL)
	b.pause = func(int) time.Duration { d.answer.Store(404); return time.Millisecond }
	b.onEvent(groupEvent(textOf("hello")))
	eventually(t, "the return to WhatsApp", func() bool { return b.device.did() == "disconnect connect" })
	if n := b.counts(); n.Dropped[dropNotLinked] != 1 || n.Delivered != 0 {
		t.Errorf("counts %+v", n)
	}
}

func TestThePauseGrows(t *testing.T) {
	last := time.Duration(0)
	for try := range 7 {
		if p := pauseFor(try); p <= last {
			t.Errorf("try %d waits %s after %s", try, p, last)
		} else {
			last = p
		}
	}
	if pauseFor(0) != 5*time.Second || pauseFor(1000) != 5*time.Minute {
		t.Errorf("%s to %s", pauseFor(0), pauseFor(1000))
	}
}

// Each event that is no group message is done at once. An answer of false
// would stop its acknowledgement too.
func TestNoOtherEventIsHeldBack(t *testing.T) {
	d := newDoor(t, 500)
	b := newBench(t, d.URL)
	private := groupEvent(textOf("hello"))
	private.Info.Chat = testPhone
	for _, evt := range []any{
		private, &events.UndecryptableMessage{}, &events.Receipt{}, &events.Presence{}, &events.HistorySync{},
		&events.Connected{}, &events.Disconnected{}, &events.JoinedGroup{}, &events.GroupInfo{}, &events.StreamError{},
		&events.PushName{}, &events.OfflineSyncCompleted{}, &events.IdentityChange{}, "something new",
	} {
		if !b.onEvent(evt) {
			t.Errorf("%T is held back", evt)
		}
	}
	if len(d.got()) != 0 {
		t.Errorf("the gateway got %+v", d.got())
	}
	if n := b.counts().Dropped; n[dropDirect] != 1 || n[dropUnreadable] != 1 {
		t.Errorf("counts %+v", n)
	}
}

func TestAGroupWithATimerIsNotRead(t *testing.T) {
	d := newDoor(t, 200)
	b := newBench(t, d.URL)
	b.device.groups = []*types.GroupInfo{{JID: testGroup, GroupEphemeral: types.GroupEphemeral{IsEphemeral: true}}}
	say := func() int { b.onEvent(groupEvent(textOf("hello"))); return len(d.got()) }
	if say() != 0 {
		t.Error("read a group with a timer")
	}
	b.onEvent(&events.GroupInfo{JID: testGroup, Ephemeral: &types.GroupEphemeral{}})
	if say() != 1 {
		t.Error("did not read it after the timer went")
	}
	b.onEvent(&events.GroupInfo{JID: testGroup, Ephemeral: &types.GroupEphemeral{IsEphemeral: true, DisappearingTimer: 86400}})
	if say() != 1 {
		t.Error("read it after the timer came back")
	}
	b.onEvent(&events.JoinedGroup{GroupInfo: types.GroupInfo{JID: testGroup}})
	if say() != 2 || b.device.groupsAsked != 1 {
		t.Errorf("%d messages, and %d questions to WhatsApp", len(d.got()), b.device.groupsAsked)
	}
	// A new connection asks again: the timer may be back.
	b.onEvent(&events.Connected{})
	if say() != 2 || b.device.groupsAsked != 2 {
		t.Errorf("%d messages, and %d questions to WhatsApp", len(d.got()), b.device.groupsAsked)
	}
}

func TestAGroupIsNotReadBeforeItsTimerIsKnown(t *testing.T) {
	d := newDoor(t, 200)
	b := newBench(t, d.URL)
	b.device.groupsErr = errors.New("no answer")
	if b.onEvent(groupEvent(textOf("hello"))) || len(d.got()) != 0 {
		t.Error("read a group with no known timer")
	}
	eventually(t, "a new connection", func() bool { return b.device.did() == "disconnect connect" })
}

func privacyOn() *events.Message {
	return groupEvent(&waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{
		Type:         waE2E.ProtocolMessage_LIMIT_SHARING.Enum(),
		LimitSharing: &waCommon.LimitSharing{SharingLimited: proto.Bool(true)},
	}})
}

func TestAGroupWithPrivacyIsStopped(t *testing.T) {
	d := newDoor(t, 200)
	b := newBench(t, d.URL)
	if !b.onEvent(privacyOn()) || !b.onEvent(groupEvent(textOf("hello"))) || len(d.got()) != 0 {
		t.Errorf("the gateway got %+v", d.got())
	}
	other := groupEvent(textOf("hello"))
	other.Info.Chat = types.NewJID("120363000000000002", types.GroupServer)
	if !b.onEvent(other) || len(d.got()) != 1 {
		t.Error("the other group stopped too")
	}
	if kept, err := b.store.stoppedGroups(b.ctx); err != nil || !kept[testGroup.String()] || len(kept) != 1 {
		t.Errorf("the store keeps %v, %v", kept, err)
	}
	if n := b.counts(); n.StoppedGroups != 1 || n.Dropped[dropPrivacy] != 2 || n.LastError != "group_privacy_on" {
		t.Errorf("state %+v", n)
	}
}

func TestAStopThatTheStoreDoesNotKeepIsNotAcknowledged(t *testing.T) {
	b := newBench(t, newDoor(t, 200).URL)
	_ = b.store.Close()
	for range 2 {
		if b.onEvent(privacyOn()) {
			t.Error("acknowledged a stop that nobody kept")
		}
	}
	if !b.isStopped(testGroup.String()) {
		t.Error("the group is read until a restart")
	}
}

func TestASecretEditIsAnEdit(t *testing.T) {
	secret := func() *events.Message {
		return groupEvent(&waE2E.Message{SecretEncryptedMessage: &waE2E.SecretEncryptedMessage{
			SecretEncType:    waE2E.SecretEncryptedMessage_MESSAGE_EDIT.Enum(),
			TargetMessageKey: &waCommon.MessageKey{ID: proto.String("3EB0TARGET")},
		}})
	}
	for name, inner := range map[string]*waE2E.Message{
		"the text":         textOf("The truck is here"),
		"a wrapped edit":   edited(textOf("The truck is here")),
		"an edit protocol": edited(textOf("The truck is here")).GetEditedMessage().GetMessage(),
	} {
		d := newDoor(t, 200)
		b := newBench(t, d.URL)
		b.device.secret = inner
		if !b.onEvent(secret()) || len(d.got()) != 1 {
			t.Fatalf("%s: the gateway got %+v", name, d.got())
		}
		if m := d.got()[0].Messages[0]; m.Op != "edit" || m.TargetID != "3EB0TARGET" || m.Body != "The truck is here" {
			t.Errorf("%s: got %+v", name, m)
		}
	}
	b := newBench(t, newDoor(t, 200).URL)
	if !b.onEvent(secret()) || b.counts().Dropped[dropUnreadable] != 1 {
		t.Errorf("counts %+v", b.counts().Dropped)
	}
}

// The end of the link stops this device. devices_test.go proves that it
// stops no other device and not the process.
func TestTheLinkEndsTheDevice(t *testing.T) {
	for code, c := range map[string]struct {
		evt events.PermanentDisconnect
		why string
	}{
		"whatsapp_logged_out":      {&events.LoggedOut{Reason: events.ConnectFailureLoggedOut}, "logged_out"},
		"whatsapp_banned":          {&events.TemporaryBan{Code: events.TempBanBlockedByUsers}, "banned"},
		"whatsapp_replaced":        {&events.StreamReplaced{}, "disconnected"},
		"whatsapp_client_outdated": {&events.ClientOutdated{}, "disconnected"},
		"whatsapp_refused_409":     {&events.ConnectFailure{Reason: events.ConnectFailureBadUserAgent, Message: "CANARY"}, "disconnected"},
	} {
		b := newBench(t, "http://127.0.0.1:1")
		b.onEvent(c.evt)
		if why := <-b.ended; why != c.why || b.counts().LastError != code {
			t.Errorf("end %q with %q, want %q and %q", why, b.counts().LastError, c.why, code)
		}
	}
}

func TestAConnectionThatBreaksAgainAndAgainStopsTheDevice(t *testing.T) {
	b := newBench(t, "http://127.0.0.1:1")
	for range maxBreaks {
		b.onEvent(&events.Disconnected{})
	}
	if len(b.ended) != 0 {
		t.Fatal("the device stopped too soon")
	}
	b.onEvent(&events.Disconnected{})
	if why := <-b.ended; why != "disconnected" {
		t.Errorf("end %q", why)
	}
	b.onEvent(&events.Disconnected{})
	if len(b.ended) != 0 {
		t.Error("the device stopped twice")
	}
}

// whatsmeow takes a panic in a handler for a success.
func TestAPanicIsNotAcknowledged(t *testing.T) {
	b := newBench(t, newDoor(t, 200).URL)
	b.gateway = nil
	if b.onEvent(groupEvent(textOf("hello"))) || b.counts().LastError != "handler_panic" {
		t.Error("acknowledged a message that the service did not handle")
	}
}

// No text, name, phone or group reaches a log, the state file or the screen.
func TestNothingReadableLeavesExceptToTheGateway(t *testing.T) {
	const text, name, phone, group = "CANARY-text", "CANARY-name", "919811111111", "919822222222-1400000000"
	screen, err := os.Create(filepath.Join(t.TempDir(), "screen"))
	if err != nil {
		t.Fatal(err)
	}
	stdout, stderr := os.Stdout, os.Stderr
	os.Stdout, os.Stderr = screen, screen
	defer func() { os.Stdout, os.Stderr = stdout, stderr }()

	d := newDoor(t, 500)
	b := newBench(t, d.URL)
	say := func(m *waE2E.Message) *events.Message {
		e := groupEvent(m)
		e.Info.PushName = name
		e.Info.Sender = types.NewJID(phone, types.DefaultUserServer)
		e.Info.Chat = types.NewJID(group, types.GroupServer) // the shape of an older group
		return e
	}
	b.onEvent(say(textOf(text)))
	eventually(t, "a second try", func() bool { return len(d.got()) > 1 })
	d.answer.Store(200)
	eventually(t, "the return to WhatsApp", func() bool { return strings.HasSuffix(b.device.did(), " connect") })
	for _, evt := range []any{
		say(textOf(text)), say(revoked()), say(edited(textOf(text))),
		say(&waE2E.Message{ViewOnceMessage: wrapped(&waE2E.Message{ImageMessage: &waE2E.ImageMessage{Caption: proto.String(text)}})}),
		say(&waE2E.Message{LimitSharingMessage: wrapped(&waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{
			Type: waE2E.ProtocolMessage_LIMIT_SHARING.Enum()}})}),
		&events.UndecryptableMessage{Info: say(textOf(text)).Info},
		&events.ConnectFailure{Reason: 418, Message: text}, &events.Connected{}, &events.Disconnected{},
	} {
		b.onEvent(evt)
	}
	quiet := quietLog{b.relay.log}
	for _, warn := range []func(string, ...any){quiet.Warnf, quiet.Errorf, quiet.Infof, quiet.Debugf, quiet.Sub(phone).Warnf} {
		warn("a warning about %s in %s: %v", phone, group, text)
	}
	// Two libraries print by themselves.
	silence()
	signalLog.Error(text)
	log.Print(text)
	b.state.save()
	if !strings.Contains(b.out.String(), "whatsmeow: a warning about <x> in <x>: <x>") {
		t.Error("the pattern of a warning is lost")
	}
	if got := d.got()[0].Messages[0]; got.Body != text || got.SenderPhone != phone {
		t.Fatalf("the gateway got %+v", got)
	}
	file, err := os.ReadFile(b.state.path)
	if err != nil || !bytes.Contains(file, []byte(`"stopped_groups": 1`)) {
		t.Fatalf("the state file: %v\n%s", err, file)
	}
	shown, err := os.ReadFile(screen.Name())
	if err != nil {
		t.Fatal(err)
	}
	for place, all := range map[string]string{"the log": b.out.String(), "the state file": string(file), "the screen": string(shown)} {
		for _, secret := range []string{text, name, phone, "919822222222", testSecret, testKey} {
			if strings.Contains(all, secret) {
				t.Errorf("%s holds %q:\n%s", place, secret, all)
			}
		}
	}
	if info, err := os.Stat(b.state.path); err != nil || info.Mode().Perm() != 0o600 {
		t.Errorf("the state file: %v", err)
	}
}

// ── The fixes of the review of 3dca831bd1 ────────────────────────────────

func adminList(admin types.JID) []*types.GroupInfo {
	return []*types.GroupInfo{{JID: testGroup, Participants: []types.GroupParticipant{
		{JID: admin, IsAdmin: true},
		{JID: types.NewJID("919800000009", types.DefaultUserServer)},
	}}}
}

// Fix 1: a delete only takes text away, so nothing may stop it.
func TestADeleteAlwaysPasses(t *testing.T) {
	cases := map[string]func(b *bench) *events.Message{
		"in a stopped group": func(b *bench) *events.Message {
			if !b.onEvent(privacyOn()) {
				t.Fatal("the stop failed")
			}
			return groupEvent(revoked())
		},
		"in a group with a timer": func(b *bench) *events.Message {
			b.device.groups = []*types.GroupInfo{{JID: testGroup, GroupEphemeral: types.GroupEphemeral{IsEphemeral: true}}}
			return groupEvent(revoked())
		},
		"from the phone of the SIM": func(b *bench) *events.Message {
			e := groupEvent(revoked())
			e.Info.IsFromMe = true
			return e
		},
		"with the privacy mark on it": func(b *bench) *events.Message {
			m := revoked()
			m.MessageContextInfo = &waE2E.MessageContextInfo{LimitSharing: &waCommon.LimitSharing{SharingLimited: proto.Bool(true)}}
			return groupEvent(m)
		},
	}
	for name, make := range cases {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			b := newBench(t, d.URL)
			if !b.onEvent(make(b)) {
				t.Fatal("the delete was not acknowledged")
			}
			got := d.got()
			if len(got) != 1 || got[0].Messages[0].Op != "delete" || got[0].Messages[0].TargetID != "3EB0TARGET" {
				t.Fatalf("the gateway got %+v", got)
			}
		})
	}
	// Only a delete: our own edit and a new message in a stopped group stay here.
	d := newDoor(t, 200)
	b := newBench(t, d.URL)
	own := groupEvent(edited(textOf("hello")))
	own.Info.IsFromMe = true
	b.onEvent(own)
	b.onEvent(privacyOn())
	b.onEvent(groupEvent(textOf("hello")))
	if len(d.got()) != 0 {
		t.Errorf("the gateway got %+v", d.got())
	}
}

// Fix 2: an id that clean() empties would be refused, and hold the line.
func TestAnIDThatCleanEmptiesIsDropped(t *testing.T) {
	empty := func(m *waE2E.Message) *waE2E.Message {
		switch change := m.GetProtocolMessage(); {
		case change != nil:
			change.Key.ID = proto.String("\x00")
		default:
			m.EditedMessage.Message.ProtocolMessage.Key.ID = proto.String("\x00\x00")
		}
		return m
	}
	nul := groupEvent(textOf("hello"))
	nul.Info.ID = "\x00"
	for name, e := range map[string]*events.Message{
		"a delete": groupEvent(empty(revoked())),
		"an edit":  groupEvent(empty(edited(textOf("hello")))),
		"a new id": nul,
	} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 422)
			b := newBench(t, d.URL)
			b.stay()
			if !b.onEvent(e) || len(d.got()) != 0 || b.counts().Dropped[dropBadID] != 1 {
				t.Errorf("the gateway got %+v, counts %+v", d.got(), b.counts().Dropped)
			}
		})
	}
}

// Fix 3: a hole reaches the gateway.
func TestAHoleReachesTheGateway(t *testing.T) {
	t.Run("a message that did not decrypt", func(t *testing.T) {
		d := newDoor(t, 200)
		b := newBench(t, d.URL)
		e := groupEvent(textOf("x"))
		if !b.onEvent(&events.UndecryptableMessage{Info: e.Info}) {
			t.Fatal("held back")
		}
		got := d.got()
		if len(got) != 1 || got[0].Gap == nil || got[0].GroupID != testGroup.String() || len(got[0].Messages) != 0 {
			t.Fatalf("the gateway got %+v", got)
		}
		if g := *got[0].Gap; g.Reason != "undecryptable" || g.MessageID != "3EB0000001" || g.From != "2026-12-10T13:00:00Z" || g.To != g.From {
			t.Errorf("gap %+v", g)
		}
	})
	t.Run("a long time away", func(t *testing.T) {
		d := newDoor(t, 200)
		b := newBench(t, d.URL)
		b.onEvent(&events.Disconnected{})
		b.onEvent(&events.Connected{})
		if len(d.got()) != 0 {
			t.Fatalf("a short break is a hole: %+v", d.got())
		}
		b.onEvent(&events.Disconnected{})
		b.mu.Lock()
		b.awayFrom = time.Now().Add(-time.Hour)
		b.mu.Unlock()
		b.onEvent(&events.Connected{})
		got := d.got()
		if len(got) != 1 || got[0].Gap == nil || got[0].Gap.Reason != "offline" || got[0].GroupID != "" {
			t.Fatalf("the gateway got %+v", got)
		}
		b.onEvent(&events.Connected{})
		if len(d.got()) != 1 {
			t.Error("one time away gave two holes")
		}
	})
	t.Run("a stop of the service", func(t *testing.T) {
		path := filepath.Join(t.TempDir(), stateFile)
		if err := os.WriteFile(path, []byte(`{"updated_at": "2026-12-01T00:00:00Z", "connected": true}`), 0o600); err != nil {
			t.Fatal(err)
		}
		if at := lastSaved(path); !at.Equal(time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)) {
			t.Errorf("last saved %s", at)
		}
		if !lastSaved(filepath.Join(t.TempDir(), "none")).IsZero() {
			t.Error("a first start has a hole")
		}
	})
	t.Run("a hole that the gateway does not take waits in the line", func(t *testing.T) {
		d := newDoor(t, 503)
		b := newBench(t, d.URL)
		b.stay()
		b.onEvent(&events.UndecryptableMessage{Info: groupEvent(textOf("x")).Info})
		b.mu.Lock()
		held := len(b.held)
		b.mu.Unlock()
		if held != 1 {
			t.Errorf("%d held", held)
		}
	})
}

// Fix 4: by_admin is true only for an admin on the list of the group.
func TestByAdminComesFromTheListOfTheGroup(t *testing.T) {
	for name, c := range map[string]struct {
		list []*types.GroupInfo
		want bool
	}{
		"an admin by LID":   {adminList(testLID), true},
		"an admin by phone": {adminList(testPhone), true},
		"no admin":          {adminList(types.NewJID("919800000007", types.DefaultUserServer)), false},
		"no list entry":     {nil, false},
	} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			b := newBench(t, d.URL)
			b.device.groups = c.list
			e := groupEvent(revoked())
			e.Info.Edit = types.EditAttributeAdminRevoke // a claim, and no proof
			b.onEvent(e)
			if got := d.got(); len(got) != 1 || got[0].Messages[0].ByAdmin != c.want {
				t.Errorf("the gateway got %+v", got)
			}
		})
	}
	// A demotion makes the service ask again.
	d := newDoor(t, 200)
	b := newBench(t, d.URL)
	b.device.groups = adminList(testLID)
	b.onEvent(groupEvent(revoked()))
	b.device.groups = adminList(types.NewJID("919800000007", types.DefaultUserServer))
	b.onEvent(&events.GroupInfo{JID: testGroup, Demote: []types.JID{testLID}})
	b.onEvent(groupEvent(revoked()))
	if got := d.got(); len(got) != 2 || !got[0].Messages[0].ByAdmin || got[1].Messages[0].ByAdmin {
		t.Errorf("the gateway got %+v", got)
	}
}

// Fix 6: a list of the groups that never comes stops the device.
func TestAListThatNeverComesStopsTheDevice(t *testing.T) {
	b := newBench(t, newDoor(t, 200).URL)
	b.stay()
	b.device.groupsErr = errors.New("no answer")
	for range maxBreaks + 1 {
		if b.onEvent(groupEvent(textOf("hello"))) {
			t.Fatal("acknowledged a message of an unknown group")
		}
	}
	select {
	case why := <-b.ended:
		if why != "disconnected" {
			t.Errorf("end %q", why)
		}
	default:
		t.Error("the device goes on")
	}
}

// The second review: a hole survives a restart, and no hole is false.
func TestAHoleSurvivesARestart(t *testing.T) {
	d := newDoor(t, 503)
	b := newBench(t, d.URL)
	b.stay()
	from := time.Now().Add(-time.Hour).Truncate(time.Second)
	b.mu.Lock()
	b.awayFrom = from // the break began an hour ago
	b.mu.Unlock()
	b.onEvent(&events.Disconnected{})
	b.state.save() // the ticker saves while the service is away
	if at := lastSaved(b.state.path); !at.Equal(from) {
		t.Fatalf("a restart reads %s, and the time away began at %s", at, from)
	}
	// The gap goes, but the gateway does not take it: the start stays.
	b.onEvent(&events.Connected{})
	if b.counts().AwaySince == "" {
		t.Fatal("a gap that nobody took was forgotten")
	}
	// Now the gateway takes it, and the start goes.
	b.mu.Lock()
	held := b.held
	b.held = nil
	b.holding = false
	b.mu.Unlock()
	d.answer.Store(200)
	for _, h := range held {
		b.report(h)
	}
	// The hold left WhatsApp again, so a newer time away may stand. The old
	// one, which the gateway took, must not.
	if got := b.counts().AwaySince; got == from.UTC().Format(time.RFC3339) {
		t.Errorf("away since %q after the gateway took the gap", got)
	}
}

func TestNoHoleForAMessageThatNeverComes(t *testing.T) {
	info := groupEvent(textOf("x")).Info
	for name, e := range map[string]*events.UndecryptableMessage{
		"a view-once":   {Info: info, IsUnavailable: true, UnavailableType: events.UnavailableTypeViewOnce},
		"a sender drop": {Info: info, IsUnavailable: true, UnavailableType: events.UnavailableTypeSenderDrop},
		"a hidden kind": {Info: info, DecryptFailMode: events.DecryptFailHide},
	} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			b := newBench(t, d.URL)
			if !b.onEvent(e) || len(d.got()) != 0 {
				t.Errorf("the gateway got %+v", d.got())
			}
		})
	}
	t.Run("a group with a timer", func(t *testing.T) {
		d := newDoor(t, 200)
		b := newBench(t, d.URL)
		b.known = map[string]*groupFacts{testGroup.String(): {timer: true}}
		b.onEvent(&events.UndecryptableMessage{Info: info})
		if len(d.got()) != 0 || b.device.groupsAsked != 0 {
			t.Errorf("the gateway got %+v, WhatsApp was asked %d times", d.got(), b.device.groupsAsked)
		}
	})
	// A lost sender key fails each message of one person for a while. Each
	// one is a real hole, so none may be dropped.
	t.Run("each message of one sender", func(t *testing.T) {
		d := newDoor(t, 200)
		b := newBench(t, d.URL)
		for i := range 3 {
			one := info
			one.ID = types.MessageID("3EB000000" + strconv.Itoa(i))
			b.onEvent(&events.UndecryptableMessage{Info: one})
		}
		if len(d.got()) != 3 {
			t.Errorf("%d gaps", len(d.got()))
		}
	})
}

// A second restart before the gateway takes the gap still knows the start.
func TestTwoRestartsKeepTheStartOfTheTimeAway(t *testing.T) {
	path := filepath.Join(t.TempDir(), stateFile)
	const from = "2026-12-01T00:00:00Z"
	if err := os.WriteFile(path, []byte(`{"updated_at": "2026-12-01T06:00:00Z", "away_since": "`+from+`", "announced": true}`), 0o600); err != nil {
		t.Fatal(err)
	}
	st := runState(path)
	if away := lastAway(st); away.Format(time.RFC3339) != from {
		t.Fatalf("the first restart reads %s", away)
	}
	st.save() // the ticker of the new run
	again := runState(path)
	if away := lastAway(again); away.Format(time.RFC3339) != from {
		t.Errorf("the second restart reads %s", away)
	}
	if !again.isAnnounced() {
		t.Error("a restart forgot that the gateway took `paired`")
	}
}

// whatsmeow dispatches each event in its own goroutine, so a Disconnected
// event can come between the two steps of onBack. This runs that order.
func TestAShortBreakKeepsANewerTimeAway(t *testing.T) {
	b := newBench(t, newDoor(t, 200).URL)
	b.onEvent(&events.Disconnected{}) // a short break begins
	from := b.endAway()               // Connected: the first step of onBack
	b.markAway()                      // a second Disconnected runs here
	b.mu.Lock()
	newer := b.awayFrom.UTC().Format(time.RFC3339)
	b.mu.Unlock()
	b.settleAway(from) // the second step of onBack
	if got := b.counts().AwaySince; got != newer {
		t.Errorf("away since %q, want the newer start %q", got, newer)
	}
}
