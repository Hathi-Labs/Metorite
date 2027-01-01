package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/proto/waCommon"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	"google.golang.org/protobuf/proto"
)

const linkMe = "Link me: ABCDE12345"

var (
	ashaLID   = types.NewJID("300000000000001", types.HiddenUserServer)
	ashaPhone = types.NewJID("919800000009", types.DefaultUserServer)
	raviLID   = types.NewJID("300000000000002", types.HiddenUserServer)
	raviPhone = types.NewJID("919800000010", types.DefaultUserServer)
)

// directEvent is a direct message, as whatsmeow gives it.
func directEvent(id string, lid, phone types.JID, m *waE2E.Message) *events.Message {
	e := &events.Message{RawMessage: m, Info: types.MessageInfo{
		MessageSource: types.MessageSource{Chat: lid, Sender: lid, SenderAlt: phone},
		ID:            id, PushName: "CANARY-name", Timestamp: time.Now(),
	}}
	return e.UnwrapRaw()
}

func says(id, text string) *events.Message { return directEvent(id, ashaLID, ashaPhone, textOf(text)) }

func (d *door) direct() []directBody {
	d.mu.Lock()
	defer d.mu.Unlock()
	return slices.Clone(d.directs)
}

func (d *door) set(change func()) {
	d.mu.Lock()
	defer d.mu.Unlock()
	change()
}

func sendID(n int) string { return fmt.Sprintf("3EB0%018X", n) }

func (c *controlBench) direct(t *testing.T, org, to, kind string, n int) reply {
	t.Helper()
	return c.callWith(t, pathDirect, org, fmt.Sprintf(`{"to":%q,"id":%q,"kind":%q,"text":"CANARY-out"}`, to, sendID(n), kind))
}

func (c *controlBench) mode(t *testing.T, org string, on bool) {
	t.Helper()
	got := c.callWith(t, pathDirectMode, org, fmt.Sprintf(`{"on":%v}`, on))
	if got.status != 200 || got.body["on"] != on {
		t.Fatalf("direct-mode: %d %v", got.status, got.body)
	}
}

// takes makes the fake WhatsApp of one org take each send.
func (c *controlBench) takes(t *testing.T, org string) *[]sent {
	t.Helper()
	posts := &[]sent{}
	fake := c.fake(t, org)
	fake.mu.Lock()
	defer fake.mu.Unlock()
	fake.send = func(_ context.Context, to types.JID, m *waE2E.Message, extra []whatsmeow.SendRequestExtra) (whatsmeow.SendResponse, error) {
		*posts = append(*posts, sent{to, m, extra[0]})
		return whatsmeow.SendResponse{Timestamp: time.Unix(1765432200, 0)}, nil
	}
	return posts
}

// teamBench is one connected device of testOrg.
func teamBench(t *testing.T) (*controlBench, *door, *[]sent) {
	t.Helper()
	d := newDoor(t, 200)
	b := newControlBench(t, d, 2)
	seedDevice(t, b.cfg.stateDir, testOrg, "15550000001")
	b.load()
	eventually(t, "a connect", func() bool { return b.fake(t, testOrg).did() == "connect" })
	b.on(t, testOrg, &events.Connected{})
	return b, d, b.takes(t, testOrg)
}

func (c *controlBench) droppedDirect(t *testing.T, org string) int {
	t.Helper()
	s := c.device(t, org).relay.state
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.now.Dropped[dropDirect]
}

// Done-when 1: with no mark, the service is the service of before. A release
// restarts it on production while each switch is off.
func TestWithNoMarkNothingGoesInOrOut(t *testing.T) {
	b, d, posts := teamBench(t)
	for i, text := range []string{"CANARY hello", linkMe, "STOP", "START"} {
		if !b.on(t, testOrg, says(fmt.Sprint("A", i), text)) {
			t.Errorf("%q was not acknowledged", text)
		}
	}
	if got := d.direct(); len(got) != 0 {
		t.Errorf("the door got %+v", got)
	}
	if n := b.droppedDirect(t, testOrg); n != 4 {
		t.Errorf("%d messages counted as direct, not 4", n)
	}
	wants(t, "a send", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), refuse, "off")
	if len(*posts) != 0 {
		t.Errorf("%d sends", len(*posts))
	}
	// A group message goes as before.
	if !b.on(t, testOrg, groupEvent(textOf("to the group"))) || len(d.got()) != 1 {
		t.Error("a group message did not go")
	}
}

// Done-when 2 and 4: the member writes first, one id sends once, and the door
// can take a person off the list.
func TestOnlyAPersonWhoLinkedGetsAMessage(t *testing.T) {
	b, d, posts := teamBench(t)
	b.mode(t, testOrg, true)
	now := time.Now()
	b.fleet.now = func() time.Time { return now }

	// A stranger: the text goes nowhere, and nobody can write to that person.
	if !b.on(t, testOrg, says("S1", "CANARY hello")) || len(d.direct()) != 0 {
		t.Fatal("the text of a stranger went on, or it was not acknowledged")
	}
	wants(t, "to a stranger", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), refuse, "not_linked")
	// A code that the gateway does not know links nobody.
	d.set(func() { d.person = "none" })
	b.on(t, testOrg, says("S2", linkMe))
	wants(t, "after a bad code", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), refuse, "not_linked")

	d.set(func() { d.person = "linked" })
	b.on(t, testOrg, says("S3", linkMe))
	got := d.direct()
	if len(got) != 2 || got[1].Kind != kindLink || got[1].Text != linkMe || got[1].Phone != ashaPhone.User ||
		got[1].SenderID != ashaLID.String() || got[1].ID != "S3" || !strings.HasPrefix(got[1].Device, "15550000001") {
		t.Fatalf("the door got %+v", got)
	}
	wants(t, "a nudge", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), 200, "")
	want := &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{Text: proto.String("CANARY-out")}}
	if one := (*posts)[0]; one.to != ashaLID || string(one.extra.ID) != sendID(1) || !proto.Equal(one.m, want) || one.extra.Timeout > answerWait {
		t.Errorf("sent %+v", one)
	}
	now = now.Add(time.Hour)
	wants(t, "the same id", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), refuse, "sent")
	wants(t, "another person", b.direct(t, testOrg, raviPhone.User, kindNudge, 2), refuse, "not_linked")

	// A text of the member passes, with no phone too: the list knows it.
	b.on(t, testOrg, directEvent("S4", ashaLID, types.JID{}, textOf("What is due?")))
	if got = d.direct(); len(got) != 3 || got[2].Kind != kindText || got[2].Phone != ashaPhone.User {
		t.Fatalf("the door got %+v", got)
	}
	// The phone number has a new holder, with another LID. That person is a stranger.
	b.on(t, testOrg, directEvent("S5", raviLID, ashaPhone, textOf("CANARY who is this?")))
	if len(d.direct()) != 3 {
		t.Error("the text of the new holder of a phone went on")
	}
	// The link ended in the app. The next message says so, and the list forgets.
	d.set(func() { d.person = "none" })
	b.on(t, testOrg, says("S6", "hello"))
	b.on(t, testOrg, says("S7", "CANARY hello again"))
	if len(d.direct()) != 4 {
		t.Error("a person off the list was heard")
	}
	wants(t, "off the list", b.direct(t, testOrg, ashaPhone.User, kindNudge, 3), refuse, "not_linked")

	// Off holds at once.
	d.set(func() { d.person = "linked" })
	b.on(t, testOrg, says("S8", linkMe))
	b.mode(t, testOrg, false)
	wants(t, "off", b.direct(t, testOrg, ashaPhone.User, kindNudge, 4), refuse, "off")
	b.on(t, testOrg, says("S9", "CANARY after off"))
	if len(d.direct()) != 5 || len(*posts) != 1 {
		t.Errorf("%d bodies and %d sends", len(d.direct()), len(*posts))
	}
}

// A fault after the mark is unsure, and the same id never goes again.
func TestASendWithNoAnswerIsUnsure(t *testing.T) {
	b, _, _ := teamBench(t)
	b.mode(t, testOrg, true)
	b.on(t, testOrg, says("U1", linkMe))
	fake := b.fake(t, testOrg)
	n := 0
	fake.mu.Lock()
	fake.send = func(context.Context, types.JID, *waE2E.Message, []whatsmeow.SendRequestExtra) (whatsmeow.SendResponse, error) {
		n++
		return whatsmeow.SendResponse{}, errors.New("no answer")
	}
	fake.mu.Unlock()
	wants(t, "no answer", b.direct(t, testOrg, ashaPhone.User, kindAnswer, 1), http.StatusBadGateway, "unsure")
	wants(t, "again", b.direct(t, testOrg, ashaPhone.User, kindAnswer, 1), refuse, "sent")
	r := b.device(t, testOrg).relay
	r.direct.busy.Lock()
	wants(t, "beside another send", b.direct(t, testOrg, ashaPhone.User, kindAnswer, 2), refuse, "busy")
	r.direct.busy.Unlock()
	if n != 1 {
		t.Errorf("%d sends", n)
	}
	b.on(t, testOrg, &events.Disconnected{})
	wants(t, "away", b.direct(t, testOrg, ashaPhone.User, kindAnswer, 3), refuse, "not_connected")
}

// Done-when 4: each limit, on the store itself. The marks stay after a restart.
func TestTheLimitsHoldAfterARestart(t *testing.T) {
	ctx := context.Background()
	path := filepath.Join(t.TempDir(), storeFile)
	open := func() *sessionStore {
		s, err := openStore(ctx, path, testKey, quietLog{})
		if err != nil {
			t.Fatal(err)
		}
		return s
	}
	s := open()
	t0 := time.Date(2026, 12, 29, 9, 0, 0, 0, time.UTC)
	phone := func(i int) string { return fmt.Sprint(919800001000 + i) }
	for i := range 20 {
		if err := s.keepDirectPerson(ctx, fmt.Sprintf("%d@lid", 1000+i), phone(i), t0); err != nil {
			t.Fatal(err)
		}
	}
	id := 0
	try := func(what string, i int, kind string, at time.Time, want string) {
		t.Helper()
		id++
		to, why, err := s.markDirect(ctx, sendID(id), phone(i), kind, at)
		if err != nil || why != want || (want == "" && to != fmt.Sprintf("%d@lid", 1000+i)) {
			t.Fatalf("%s: %q %q %v, not %q", what, to, why, err, want)
		}
	}
	at := t0
	try("the first", 0, kindNudge, at, "")
	try("a nudge in the gap", 1, kindNudge, at.Add(nudgeGap-time.Millisecond), "too_soon")
	try("an answer in its gap", 1, kindAnswer, at.Add(answerGap-time.Millisecond), "too_soon")
	try("an answer after its gap", 1, kindAnswer, at.Add(answerGap), "")
	try("a clock that went back", 1, kindAnswer, at.Add(-time.Hour), "too_soon")
	for range personNudges - 1 {
		at = at.Add(time.Minute)
		try("a nudge", 0, kindNudge, at, "")
	}
	at = at.Add(time.Minute)
	try("one nudge too many for a person", 0, kindNudge, at, "day_limit")
	try("an answer to that person", 0, kindAnswer, at, "")

	if err := s.Close(); err != nil {
		t.Fatal(err)
	}
	s = open()
	defer func() { _ = s.Close() }()
	if _, why, err := s.markDirect(ctx, sendID(1), phone(0), kindNudge, at.Add(time.Hour)); why != "sent" || err != nil {
		t.Errorf("the first id after a restart: %q %v", why, err)
	}
	try("the limit after a restart", 0, kindNudge, at.Add(time.Minute), "day_limit")
	for i := personNudges; i < deviceNudges; i++ {
		at = at.Add(time.Minute)
		try("a nudge of the device", 1+i%19, kindNudge, at, "")
	}
	at = at.Add(time.Minute)
	try("one nudge too many for the device", 19, kindNudge, at, "day_limit")
	for range personSends {
		at = at.Add(answerGap)
		id++
		if _, why, err := s.markDirect(ctx, sendID(id), phone(2), kindAnswer, at); why == "day_limit" {
			break
		} else if why != "" || err != nil {
			t.Fatal(why, err)
		}
	}
	var his int
	if err := s.db.QueryRow(`SELECT count(*) FROM direct_sent WHERE phone = ?`, phone(2)).Scan(&his); err != nil || his != personSends {
		t.Errorf("one person got %d sends, not %d: %v", his, personSends, err)
	}
	try("one answer too many for a person", 2, kindAnswer, at.Add(time.Minute), "day_limit")
	var all int
	if err := s.db.QueryRow(`SELECT count(*) FROM direct_sent`).Scan(&all); err != nil {
		t.Fatal(err)
	}
	for i := all; i < deviceSends; i++ {
		at = at.Add(answerGap)
		try("a send of the device", 3+i%16, kindAnswer, at, "")
	}
	try("one send too many for the device", 0, kindAnswer, at.Add(time.Minute), "day_limit")

	// A day later the limits are new. An answer needs a message of that day.
	at = at.Add(oneDay + time.Minute)
	try("an answer with no message of today", 0, kindAnswer, at, "no_message")
	try("a nudge of the next day", 0, kindNudge, at, "")
	if _, why, _ := s.markDirect(ctx, sendID(1), phone(0), kindNudge, at.Add(time.Hour)); why != "sent" {
		t.Errorf("the first id on the next day: %q", why)
	}
}

// Done-when 5: a door that fails never stops the groups, and the message goes
// when the door is back. The device stays at WhatsApp.
func TestAFaultOfTheDirectDoorLeavesTheGroupsAlone(t *testing.T) {
	b, d, _ := teamBench(t)
	b.mode(t, testOrg, true)
	b.on(t, testOrg, says("F0", linkMe))
	r := b.device(t, testOrg).relay
	r.pause = func(int) time.Duration { return 30 * time.Millisecond }

	d.set(func() { d.directGives = 503 })
	for _, id := range []string{"F1", "F2"} {
		if b.on(t, testOrg, says(id, "STOP")) {
			t.Error("a message that nobody took was acknowledged")
		}
	}
	if b.on(t, testOrg, says("F1", "STOP")) {
		t.Error("the same message was acknowledged")
	}
	if !b.on(t, testOrg, groupEvent(textOf("to the group"))) || len(d.got()) != 1 {
		t.Error("the groups wait")
	}
	d.set(func() { d.directGives, d.directs = 0, nil })
	eventually(t, "both messages", func() bool { return len(d.direct()) == 2 })
	if got := d.direct(); got[0].ID != "F1" || got[1].ID != "F2" {
		t.Errorf("the order is %s, %s", got[0].ID, got[1].ID)
	}
	eventually(t, "an empty line", func() bool { return !r.direct.mustWait() })

	// A body that the door never takes does not stop the line.
	d.set(func() { d.directGives = 422 })
	if !b.on(t, testOrg, says("F3", "hello")) {
		t.Error("a refused body comes again and again")
	}
	// A door that hangs holds a group message for a short time only.
	gate := make(chan struct{})
	d.set(func() { d.directGives, d.directGate = 0, gate })
	from := time.Now()
	if b.on(t, testOrg, says("F4", "hello")) {
		t.Error("acknowledged with no answer")
	}
	if took := time.Since(from); took > firstTry+lockWait+3*time.Second {
		t.Errorf("the handler waited %s", took)
	}
	d.set(func() { d.directGate = nil })
	close(gate)
	if did := b.fake(t, testOrg).did(); did != "connect" {
		t.Errorf("the device did %q", did)
	}
	// A panic drops one message, and it is no break of the connection.
	r.store = nil
	if !b.on(t, testOrg, says("F5", "hello")) || len(r.breaks) != 0 {
		t.Error("a panic is a break")
	}
	r.store = b.device(t, testOrg).store
}

// Who a person is must be sure: a link needs the LID and the phone.
func TestALinkNeedsTheLIDAndThePhone(t *testing.T) {
	b, d, _ := teamBench(t)
	b.mode(t, testOrg, true)
	b.on(t, testOrg, directEvent("H1", ashaLID, types.JID{}, textOf(linkMe)))
	b.on(t, testOrg, directEvent("H2", ashaPhone, types.JID{}, textOf(linkMe)))
	if len(d.direct()) != 0 {
		t.Errorf("the door got %+v", d.direct())
	}
	// The phone as the sender, with the LID beside it, is the same person.
	b.on(t, testOrg, directEvent("H3", ashaPhone, ashaLID, textOf(linkMe)))
	b.on(t, testOrg, says("H4", "STOP"))
	if got := d.direct(); len(got) != 2 || got[0].SenderID != ashaLID.String() || got[1].SenderID != ashaLID.String() {
		t.Errorf("the door got %+v", got)
	}
}

// A STOP right after a link message waits behind it, and is not lost.
func TestATextBehindAWaitingLinkIsNotLost(t *testing.T) {
	b, d, _ := teamBench(t)
	b.mode(t, testOrg, true)
	r := b.device(t, testOrg).relay
	r.pause = func(int) time.Duration { return 30 * time.Millisecond }
	d.set(func() { d.directGives = 503 })
	if b.on(t, testOrg, says("L1", linkMe)) || b.on(t, testOrg, says("L2", "STOP")) {
		t.Fatal("acknowledged with no answer")
	}
	b.on(t, testOrg, directEvent("L3", raviLID, raviPhone, textOf("CANARY of a stranger")))
	for i := range hisWaiting + 5 {
		b.on(t, testOrg, says(fmt.Sprint("M", i), "more"))
	}
	r.direct.mu.Lock()
	if n := len(r.direct.waiting); n != hisWaiting {
		t.Errorf("%d messages of one person wait", n)
	}
	r.direct.mu.Unlock()
	d.set(func() { d.directGives, d.directs = 0, nil })
	eventually(t, "an empty line", func() bool { return !r.direct.mustWait() })
	got := d.direct()
	if len(got) != hisWaiting || got[0].ID != "L1" || got[1].ID != "L2" || got[1].Phone != ashaPhone.User {
		t.Errorf("the door got %+v", got)
	}

	// The gateway refused the code, so the text behind it goes nowhere.
	b.on(t, testOrg, says("L4", "hello")) // still linked
	d.set(func() { d.person = "none" })
	b.on(t, testOrg, says("L5", "hello")) // off the list
	d.set(func() { d.directGives = 503 })
	b.on(t, testOrg, says("L6", linkMe))
	b.on(t, testOrg, says("L7", "CANARY"))
	d.set(func() { d.directGives, d.directs = 0, nil })
	eventually(t, "an empty line", func() bool { return !r.direct.mustWait() })
	if got = d.direct(); len(got) != 1 || got[0].ID != "L6" {
		t.Errorf("the door got %+v", got)
	}
}

// After a long outage the old messages go at once, and the newer ones do not
// wait for the long pause of the ones before them.
func TestTheLineRecoversAfterALongOutage(t *testing.T) {
	b, d, _ := teamBench(t)
	b.mode(t, testOrg, true)
	b.on(t, testOrg, says("O0", linkMe))
	r := b.device(t, testOrg).relay
	r.pause = func(try int) time.Duration {
		if try < 5 {
			return 10 * time.Millisecond
		}
		return time.Hour // the line must never get here
	}
	line := &r.direct
	hourAgo := time.Now().Add(-waitingFor - time.Minute)
	d.set(func() { d.directs = nil })
	line.mu.Lock()
	for i, since := range []time.Time{hourAgo, hourAgo, hourAgo, hourAgo, hourAgo, hourAgo, time.Now()} {
		one, _ := directOf(says(fmt.Sprint("O", i+1), "hello"))
		one.since = since
		line.waiting = append(line.waiting, one)
	}
	line.running = true
	line.mu.Unlock()
	go r.retryDirect()
	eventually(t, "the newest one", func() bool { return !line.mustWait() })
	if got := d.direct(); len(got) != 1 || got[0].ID != "O7" {
		t.Errorf("the door got %+v", got)
	}
	eventually(t, "the end of the goroutine", func() bool { line.mu.Lock(); defer line.mu.Unlock(); return !line.running })

	// A panic takes one message out, and frees the lock and the line.
	r.store = nil
	for i, text := range []string{linkMe, "hello"} {
		one, _ := directOf(says(fmt.Sprint("P", i), text))
		one.since = time.Now()
		r.waitDirect(one)
		eventually(t, "an empty line", func() bool { return !line.mustWait() })
	}
	r.store = b.device(t, testOrg).store
	wants(t, "a send after a panic", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), 200, "")
}

// Many messages and many starts of the line at one time: each one goes once.
func TestOneGoroutineWorksTheLine(t *testing.T) {
	b, d, _ := teamBench(t)
	b.mode(t, testOrg, true)
	b.on(t, testOrg, says("G0", linkMe))
	r := b.device(t, testOrg).relay
	r.pause = func(int) time.Duration { return 0 }
	d.set(func() { d.directs = nil })
	const n = 150
	for i := range n {
		one, _ := directOf(says(fmt.Sprint("G", i+1), "hello"))
		one.since = time.Now()
		r.waitDirect(one)
		if i%10 == 0 {
			eventually(t, "an empty line", func() bool { return !r.direct.mustWait() })
		}
		for r.direct.waitingNow() >= hisWaiting-1 {
			time.Sleep(time.Millisecond)
		}
	}
	eventually(t, "an empty line", func() bool { return !r.direct.mustWait() })
	got := d.direct()
	for i, one := range got {
		if one.ID != fmt.Sprint("G", i+1) {
			t.Fatalf("message %d is %s", i+1, one.ID)
		}
	}
	if len(got) != n {
		t.Errorf("%d messages of %d", len(got), n)
	}
}

func (l *directLine) waitingNow() int {
	l.mu.Lock()
	defer l.mu.Unlock()
	return len(l.waiting)
}

// The store and the process say the same: one call changes the mark at a time.
func TestTheModeIsOneThing(t *testing.T) {
	b, _, _ := teamBench(t)
	d := b.device(t, testOrg)
	line := &d.relay.direct
	line.modes.Lock() // another call is at work
	done := make(chan struct{})
	go func() { b.fleet.setDirectMode(context.Background(), testOrg, true); close(done) }()
	select {
	case <-done:
		t.Error("two calls change the mark at one time")
	case <-time.After(100 * time.Millisecond):
	}
	if line.on.Load() || d.store.isDirectOn(context.Background()) {
		t.Error("the mark changed beside another call")
	}
	line.modes.Unlock()
	<-done
	if !line.on.Load() || !d.store.isDirectOn(context.Background()) {
		t.Error("the mark is not set")
	}
}

// The values of the spec (team_chats.md §7.12.8). A larger one can get the
// number of a company blocked, so a change needs a change of this test too.
func TestTheLimitsAreTheOnesOfTheSpec(t *testing.T) {
	for name, c := range map[string][2]int64{
		"sends of a device":        {deviceSends, 300},
		"nudges of a device":       {deviceNudges, 60},
		"sends to a person":        {personSends, 60},
		"nudges to a person":       {personNudges, 8},
		"gap of a nudge":           {int64(nudgeGap / time.Second), 20},
		"gap of an answer":         {int64(answerGap / time.Second), 3},
		"hours of a day":           {int64(oneDay / time.Hour), 24},
		"days that an id is known": {int64(sentFor / oneDay), 30},
		"link tries of a person":   {personTries, 5},
		"link tries of a device":   {deviceTries, 60},
		"minutes in the line":      {int64(waitingFor / time.Minute), 60},
		"messages in the line":     {maxWaiting, 200},
		"of one person":            {hisWaiting, 20},
	} {
		if c[0] != c[1] {
			t.Errorf("%s: %d, not %d", name, c[0], c[1])
		}
	}
}

// The windows themselves, on both sides of the edge.
func TestTheEdgesOfTheWindows(t *testing.T) {
	ctx := context.Background()
	s, err := openStore(ctx, filepath.Join(t.TempDir(), storeFile), testKey, quietLog{})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = s.Close() }()
	t0 := time.Date(2026, 12, 29, 9, 0, 0, 0, time.UTC)
	if err := s.keepDirectPerson(ctx, "1000@lid", "919800001000", t0); err != nil {
		t.Fatal(err)
	}
	mark := func(id int, kind string, at time.Time, want string) {
		t.Helper()
		if _, why, err := s.markDirect(ctx, sendID(id), "919800001000", kind, at); why != want || err != nil {
			t.Errorf("%d after %s: %q %v, not %q", id, at.Sub(t0), why, err, want)
		}
	}
	for i := range personNudges {
		mark(i, kindNudge, t0.Add(time.Duration(i)*time.Minute), "")
	}
	mark(100, kindNudge, t0.Add(24*time.Hour-time.Second), "day_limit")
	mark(101, kindAnswer, t0.Add(24*time.Hour), "")
	mark(102, kindAnswer, t0.Add(24*time.Hour+time.Minute), "no_message")
	mark(103, kindNudge, t0.Add(24*time.Hour+30*time.Second), "") // the first nudge is a day old
	mark(0, kindNudge, t0.Add(30*24*time.Hour), "sent")
	mark(0, kindNudge, t0.Add(30*24*time.Hour+time.Minute), "") // and then the id is forgotten
}

// A store that fails sends nothing, and reads as off.
func TestAStoreThatFailsSendsNothing(t *testing.T) {
	b, _, posts := teamBench(t)
	b.mode(t, testOrg, true)
	b.on(t, testOrg, says("K1", linkMe))
	s := b.device(t, testOrg).store
	run := func(statement string) {
		t.Helper()
		if _, err := s.db.Exec(statement); err != nil {
			t.Fatal(err)
		}
	}
	run(`CREATE TRIGGER no_mark BEFORE INSERT ON direct_sent BEGIN SELECT RAISE(ABORT, 'full'); END`)
	wants(t, "a mark that the store refuses", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), refuse, "store")
	run(`DROP TRIGGER no_mark`)
	run(`DROP TABLE direct_on`)
	if s.isDirectOn(context.Background()) {
		t.Error("a store that does not answer reads as on")
	}
	got := b.callWith(t, pathDirectMode, testOrg, `{"on":false}`)
	wants(t, "off with a store that fails", got, refuse, "store")
	wants(t, "a send after that", b.direct(t, testOrg, ashaPhone.User, kindNudge, 2), refuse, "off")
	if len(*posts) != 0 {
		t.Errorf("%d sends", len(*posts))
	}
}

// A person who guesses codes does not reach the gateway more than 5 times.
func TestTheGatewayGetsFewGuesses(t *testing.T) {
	b, d, _ := teamBench(t)
	b.mode(t, testOrg, true)
	d.set(func() { d.person = "none" })
	for i := range personTries + 3 {
		if !b.on(t, testOrg, says(fmt.Sprint("Q", i), linkMe)) {
			t.Error("a guess comes again")
		}
	}
	if n := len(d.direct()); n != personTries {
		t.Errorf("the door got %d guesses", n)
	}
}

// While an older message waits, a newer one gets no first try.
func TestANewerMessageDoesNotPassAnOlderOne(t *testing.T) {
	b, d, _ := teamBench(t)
	b.mode(t, testOrg, true)
	b.on(t, testOrg, says("V0", linkMe))
	r := b.device(t, testOrg).relay
	gate := make(chan struct{})
	r.pause = func(int) time.Duration { <-gate; return 0 }
	d.set(func() { d.directGives = 503 })
	b.on(t, testOrg, says("V1", "START"))
	d.set(func() { d.directGives, d.directs = 0, nil })
	if b.on(t, testOrg, says("V2", "STOP")) || len(d.direct()) != 0 {
		t.Error("the newer message went first")
	}
	close(gate)
	eventually(t, "an empty line", func() bool { return !r.direct.mustWait() })
	if got := d.direct(); len(got) != 2 || got[0].ID != "V1" || got[1].ID != "V2" {
		t.Errorf("the door got %+v", got)
	}
}

// A message that comes again late never opens the window of an answer.
func TestALateMessageOpensNoWindow(t *testing.T) {
	b, _, _ := teamBench(t)
	b.mode(t, testOrg, true)
	old := says("W1", linkMe)
	old.Info.Timestamp = time.Now().Add(-25 * time.Hour)
	b.on(t, testOrg, old)
	wants(t, "an answer to an old message", b.direct(t, testOrg, ashaPhone.User, kindAnswer, 1), refuse, "no_message")
	b.on(t, testOrg, says("W2", "hello"))
	old = says("W3", "hello")
	old.Info.Timestamp = time.Now().Add(-25 * time.Hour)
	b.on(t, testOrg, old)
	wants(t, "an answer to a new message", b.direct(t, testOrg, ashaPhone.User, kindAnswer, 2), 200, "")
}

// Done-when 6, the half of the service: a link in org A opens nothing in org B.
func TestTheListOfOneOrgIsNotTheListOfAnother(t *testing.T) {
	d := newDoor(t, 200)
	f, jidA, _ := twoDevices(t, d)
	b := &controlBench{testFleet: f, keys: testKeys(t)}
	b.serve(t)
	a, o := b.takes(t, testOrg), b.takes(t, otherOrg)
	b.mode(t, testOrg, true)
	f.on(t, otherOrg, says("T0", linkMe)) // its switch is off
	b.mode(t, otherOrg, true)
	f.on(t, testOrg, says("T1", linkMe))
	f.on(t, otherOrg, says("T2", "CANARY hello"))
	got := d.direct()
	if len(got) != 1 || got[0].Device != jidA || !slices.Equal(d.directOrgs, []string{testOrg}) {
		t.Fatalf("the door got %+v for %v", got, d.directOrgs)
	}
	wants(t, "through org B", b.direct(t, otherOrg, ashaPhone.User, kindNudge, 1), refuse, "not_linked")
	wants(t, "through org A", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), 200, "")
	wants(t, "an org with no device", b.direct(t, "00000000-0000-4000-8000-000000000ccc", ashaPhone.User, kindNudge, 1), refuse, "not_connected")
	if len(*a) != 1 || len(*o) != 0 {
		t.Errorf("%d and %d sends", len(*a), len(*o))
	}
}

// Done-when 3: the text of a dropped message is in no log, no state file and no
// table of ours. The mark and the list stay after a restart, and go with a logout.
func TestNoTextStaysAndTheMarkSurvivesARestart(t *testing.T) {
	b, _, posts := teamBench(t)
	b.mode(t, testOrg, true)
	b.on(t, testOrg, says("N1", linkMe))
	b.on(t, testOrg, says("N2", "CANARY of a member"))
	b.on(t, testOrg, directEvent("N3", raviLID, raviPhone, textOf("CANARY of a stranger")))
	wants(t, "a nudge", b.direct(t, testOrg, ashaPhone.User, kindNudge, 1), 200, "")
	d := b.device(t, testOrg)
	d.relay.state.save()
	raw, err := os.ReadFile(statePath(d.dir))
	if err != nil {
		t.Fatal(err)
	}
	seen := b.out.String() + string(raw)
	for _, query := range []string{
		`SELECT coalesce(group_concat(address || phone || heard_at), '') FROM direct_people`,
		`SELECT coalesce(group_concat(id || phone || kind || at), '') FROM direct_sent`,
		`SELECT coalesce(group_concat(group_id || message_id), '') FROM answered`,
	} {
		var all string
		if err := d.store.db.QueryRow(query).Scan(&all); err != nil {
			t.Fatal(err)
		}
		if strings.Contains(all, raviPhone.User) || strings.Contains(all, raviLID.User) {
			t.Error("a table holds a stranger")
		}
		seen += all
	}
	if strings.Contains(seen, "CANARY") || strings.Contains(seen, "ABCDE12345") {
		t.Errorf("a text stayed:\n%s", seen)
	}
	if logged := b.out.String() + string(raw); strings.Contains(logged, ashaPhone.User) || strings.Contains(logged, ashaLID.User) {
		t.Errorf("a phone or a LID is in the log or the state file:\n%s", logged)
	}
	if len(*posts) != 1 {
		t.Fatalf("%d sends", len(*posts))
	}

	b.shutdown()
	next := newControlBench(t, newDoor(t, 200), 2)
	next.cfg.stateDir = b.cfg.stateDir
	next.load()
	next.fleet.now = func() time.Time { return time.Now().Add(time.Hour) }
	eventually(t, "a connect", func() bool { return next.fake(t, testOrg).did() == "connect" })
	again := next.takes(t, testOrg)
	next.on(t, testOrg, &events.Connected{})
	wants(t, "the same id after a restart", next.direct(t, testOrg, ashaPhone.User, kindNudge, 1), refuse, "sent")
	wants(t, "a new id after a restart", next.direct(t, testOrg, ashaPhone.User, kindNudge, 2), 200, "")
	if len(*again) != 1 {
		t.Errorf("%d sends after a restart", len(*again))
	}
	// A stopped device has no open store. It sends nothing.
	next.endDevice(next.device(t, testOrg), "disconnected")
	got := next.callWith(t, pathDirectMode, testOrg, `{"on":false}`)
	wants(t, "the mode of a stopped device", got, refuse, "not_connected")
	wants(t, "a stopped device", next.direct(t, testOrg, ashaPhone.User, kindNudge, 3), refuse, "not_connected")
	next.call(t, pathLogout, testOrg)
	if _, err := os.Stat(next.folder(testOrg)); !os.IsNotExist(err) {
		t.Error("the list outlives a logout")
	}
}

// A reply names the message of this chat that it answers, and no other chat.
func TestAReplyNamesItsMessage(t *testing.T) {
	quote := func(chat *string) *waE2E.Message {
		return &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{Text: proto.String("later"),
			ContextInfo: &waE2E.ContextInfo{StanzaID: proto.String("3EB0NUDGE"), RemoteJID: chat}}}
	}
	for name, c := range map[string]struct {
		m    *waE2E.Message
		want string
	}{
		"a reply":                 {quote(nil), "3EB0NUDGE"},
		"a reply in this chat":    {quote(proto.String(ashaLID.String())), "3EB0NUDGE"},
		"a reply to another chat": {quote(proto.String("120363000000000001@g.us")), ""},
		"a text":                  {textOf("later"), ""},
	} {
		got, ok := directOf(directEvent("P", ashaLID, ashaPhone, c.m))
		if !ok || got.ReplyToID != c.want {
			t.Errorf("%s gave %q, %v", name, got.ReplyToID, ok)
		}
		raw, _ := json.Marshal(got)
		if strings.Contains(string(raw), "reply_to_id") != (c.want != "") {
			t.Errorf("%s: the body has the wrong field: %s", name, raw)
		}
	}
}

// Only a new plain text of one other person passes.
func TestWhichDirectMessagesPass(t *testing.T) {
	timed := &waE2E.Message{EphemeralMessage: wrapped(textOf("STOP"))}
	forward := func(text string) *waE2E.Message {
		return &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{
			Text: proto.String(text), ContextInfo: &waE2E.ContextInfo{IsForwarded: proto.Bool(true)}}}
	}
	change := func(e *events.Message, how func(*events.Message)) *events.Message { how(e); return e }
	for name, c := range map[string]struct {
		e    *events.Message
		kind string
	}{
		"a text":              {says("P", "hello"), kindText},
		"a text with a timer": {directEvent("P", ashaLID, ashaPhone, timed), kindText},
		"a forwarded text":    {directEvent("P", ashaLID, ashaPhone, forward("hello")), kindText},
		"a link message":      {says("P", linkMe), kindLink},
		"a forwarded link":    {directEvent("P", ashaLID, ashaPhone, forward(linkMe)), ""},
		"a group":             {groupEvent(textOf(linkMe)), ""},
		"an edit":             {directEvent("P", ashaLID, ashaPhone, edited(textOf("hello"))), ""},
		"a delete": {directEvent("P", ashaLID, ashaPhone, &waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{
			Type: waE2E.ProtocolMessage_REVOKE.Enum(), Key: &waCommon.MessageKey{ID: proto.String("X")}}}), ""},
		"a poll":     {directEvent("P", ashaLID, ashaPhone, &waE2E.Message{PollCreationMessage: &waE2E.PollCreationMessage{Name: proto.String("Q")}}), ""},
		"a photo":    {directEvent("P", ashaLID, ashaPhone, &waE2E.Message{ImageMessage: &waE2E.ImageMessage{Caption: proto.String("C")}}), ""},
		"a voice":    {directEvent("P", ashaLID, ashaPhone, &waE2E.Message{AudioMessage: &waE2E.AudioMessage{PTT: proto.Bool(true)}}), ""},
		"view once":  {directEvent("P", ashaLID, ashaPhone, &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{Text: proto.String("x"), ViewOnce: proto.Bool(true)}}), ""},
		"a blank":    {says("P", " \n"), ""},
		"no id":      {says("", "hello"), ""},
		"from us":    {change(says("P", linkMe), func(e *events.Message) { e.Info.IsFromMe = true }), ""},
		"a list":     {change(says("P", linkMe), func(e *events.Message) { e.Info.Chat = types.StatusBroadcastJID }), ""},
		"a channel":  {change(says("P", linkMe), func(e *events.Message) { e.Info.Chat.Server = types.NewsletterServer }), ""},
		"two people": {change(says("P", linkMe), func(e *events.Message) { e.Info.Chat = raviLID }), ""},
	} {
		one, ok := directOf(c.e)
		if ok != (c.kind != "") || one.Kind != c.kind {
			t.Errorf("%s: %v %q, not %q", name, ok, one.Kind, c.kind)
		}
	}
	// One person has one address, in each way that WhatsApp shows them.
	byPhone, _ := directOf(directEvent("P", ashaPhone, ashaLID, textOf("hello")))
	byLID, _ := directOf(says("P", "hello"))
	if byPhone.address != ashaLID || byLID.address != ashaLID || byPhone.Phone != byLID.Phone || byPhone.SenderID != byLID.SenderID {
		t.Errorf("%+v and %+v", byPhone, byLID)
	}
}

func TestTheShapeOfALinkMessage(t *testing.T) {
	for text, good := range map[string]bool{
		linkMe: true, "link me:abcde12345": true, "  LINK  ME : ABCDE-12345 \n": true, "Link me: ABCDE 1234O": true,
		"Link me:": false, "Link me: ABCDE1234": false, "Link me: ABCDE123456": false, "Link me: ABCDE1234U": false,
		"Please Link me: ABCDE12345": false, "Link me: ABCDE12345 and more": false, "ABCDE12345": false, "Link me: ABCDE1234é": false,
	} {
		if isLinkText(text) != good {
			t.Errorf("%q: %v", text, !good)
		}
	}
	l, now := &directLine{}, time.Now()
	for i := range personTries + 1 {
		if l.mayTry(ashaLID, now) != (i < personTries) {
			t.Errorf("try %d of one person", i)
		}
	}
	for i := range deviceTries {
		if l.mayTry(types.NewJID(fmt.Sprint(4000+i), types.HiddenUserServer), now) != (i < deviceTries-personTries) {
			t.Errorf("try %d of the device", i)
		}
	}
	if !l.mayTry(ashaLID, now.Add(time.Hour)) {
		t.Error("an hour later")
	}
}

func TestABadDirectBodyIsRefused(t *testing.T) {
	good := `{"to":"919800000009","id":"` + sendID(1) + `","kind":"nudge","text":"hi"}`
	if _, ok := directAskOf([]byte(good)); !ok {
		t.Fatal("a good body was refused")
	}
	for _, c := range [][2]string{
		{`"919800000009"`, `"+919800000009"`}, {`"919800000009"`, `"919800000009@s.whatsapp.net"`}, {`"919800000009"`, `"120363000000000001@g.us"`},
		{`"919800000009"`, `""`}, {`"3EB0`, `"3EB1`}, {`"nudge"`, `"broadcast"`}, {`"nudge"`, `""`}, {`"hi"`, `" "`}, {`"hi"`, `"a\u0000"`},
		{`"hi"`, `"` + strings.Repeat("a", maxAnswer+1) + `"`}, {`"hi"}`, `"hi","org":"x"}`}, {`"hi"}`, `"hi"}{}`},
	} {
		if _, ok := directAskOf([]byte(strings.Replace(good, c[0], c[1], 1))); ok {
			t.Errorf("%s for %s passed", c[1][:min(len(c[1]), 40)], c[0])
		}
	}
	for body, want := range map[string]bool{`{"on":true}`: true, `{"on":false}`: true, `{}`: false, `{"on":null}`: false, `{"on":1}`: false, `{"on":true,"a":1}`: false} {
		if _, ok := directModeOf([]byte(body)); ok != want {
			t.Errorf("%s: %v", body, ok)
		}
	}
}

// The body of the service is the plain text of its vector, byte for byte.
func TestTheDirectBodiesMatchTheVectors(t *testing.T) {
	v := loadVectors(t)
	e := directEvent("3EB0EXAMPLE8", ashaLID, types.NewJID("15550000009", types.DefaultUserServer), textOf(linkMe))
	e.Info.Timestamp = time.Date(2025, 12, 11, 5, 50, 0, 0, time.UTC)
	one, ok := directOf(e)
	one.Device = testOwnID
	raw, err := json.Marshal(one)
	if want := v.find(t, "a link message").Plaintext; !ok || err != nil || string(raw) != want {
		t.Errorf("the body differs:\n got %s\nwant %s", raw, want)
	}
	for _, name := range []string{"a nudge to a linked member", "a direct message to a person who is not linked"} {
		if _, ok := directAskOf([]byte(v.find(t, name).Plaintext)); !ok {
			t.Errorf("%s: refused", name)
		}
	}
	if on, ok := directModeOf([]byte(v.find(t, "the direct messages go on").Plaintext)); !ok || !on {
		t.Error("the mode of the vector is refused")
	}
}
