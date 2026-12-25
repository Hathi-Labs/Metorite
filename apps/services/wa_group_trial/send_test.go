package main

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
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

const (
	askID  = "3EB0" + "0123456789ABCDEF01"
	tagID  = "3AAA0000000000000001"
	hello  = "The demo is on Friday."
	refuse = http.StatusConflict
)

func askFor(group, to, id, text string) string {
	raw, _ := json.Marshal(map[string]string{"group": group, "to": to, "id": id, "text": text})
	return string(raw)
}

// sent is one post of the fake WhatsApp.
type sent struct {
	to    types.JID
	m     *waE2E.Message
	extra whatsmeow.SendRequestExtra
}

// answerBench is one connected device in the group, whose fake WhatsApp takes
// each post, and that read one message of Asha.
func answerBench(t *testing.T) (*controlBench, *[]sent) {
	t.Helper()
	d := newDoor(t, 200)
	d.gone = []string{tagID}
	b := newControlBench(t, d, 2)
	seedDevice(t, b.cfg.stateDir, testOrg, "15550000001")
	b.load()
	return b, readyToAnswer(t, b, time.Now())
}

func readyToAnswer(t *testing.T, b *controlBench, at time.Time) *[]sent {
	t.Helper()
	eventually(t, "a connect", func() bool { return b.fake(t, testOrg).did() == "connect" })
	posts := &[]sent{}
	fake := b.fake(t, testOrg)
	fake.mu.Lock()
	fake.groups = []*types.GroupInfo{{JID: testGroup}}
	fake.send = func(_ context.Context, to types.JID, m *waE2E.Message, extra []whatsmeow.SendRequestExtra) (whatsmeow.SendResponse, error) {
		*posts = append(*posts, sent{to, m, extra[0]})
		return whatsmeow.SendResponse{Timestamp: time.Unix(1765432200, 0), Sender: types.NewJID("100000000000001", types.HiddenUserServer)}, nil
	}
	fake.mu.Unlock()
	b.on(t, testOrg, &events.Connected{})
	b.on(t, testOrg, tagAt(tagID, at))
	return posts
}

func tagAt(id string, at time.Time) *events.Message {
	return &events.Message{
		Info: types.MessageInfo{
			MessageSource: types.MessageSource{Chat: testGroup, Sender: lidJID("300000000000001"), IsGroup: true},
			ID:            id, Timestamp: at,
		},
		Message: &waE2E.Message{Conversation: proto.String("@Mira when is the demo?")},
	}
}

func (c *controlBench) ask(t *testing.T, org, group, to, id string) reply {
	t.Helper()
	return c.callWith(t, pathAnswer, org, askFor(group, to, id, hello))
}

func wants(t *testing.T, name string, got reply, status int, code string) {
	t.Helper()
	if got.status != status || (code != "" && got.body["error"] != code) {
		t.Errorf("%s: %d %v, not %d %s", name, got.status, got.body, status, code)
	}
}

func TestAnAnswerIsPlainTextThatQuotesTheMessage(t *testing.T) {
	b, posts := answerBench(t)
	got := b.ask(t, testOrg, testGroup.String(), tagID, askID)
	if got.status != 200 || got.body["sent_at"] != "2025-12-11T05:50:00Z" || got.body["sender_id"] != "100000000000001@lid" {
		t.Fatalf("%d %v", got.status, got.body)
	}
	if len(*posts) != 1 {
		t.Fatalf("%d posts", len(*posts))
	}
	one := (*posts)[0]
	// The whole message, so a button, a list, a mention or "@all" would show.
	want := &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{
		Text:        proto.String(hello),
		ContextInfo: &waE2E.ContextInfo{StanzaID: proto.String(tagID), Participant: proto.String("300000000000001@lid")},
	}}
	if !proto.Equal(one.m, want) {
		t.Errorf("posted %v", one.m)
	}
	if one.to != testGroup || one.extra.ID != askID || one.extra.Timeout <= 0 || one.extra.Timeout > answerWait {
		t.Errorf("to %v with %+v", one.to, one.extra)
	}
}

func TestOneMessageGetsOneAnswer(t *testing.T) {
	b, posts := answerBench(t)
	wants(t, "the first", b.ask(t, testOrg, testGroup.String(), tagID, askID), 200, "")
	wants(t, "the same request", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "answered")
	wants(t, "another id", b.ask(t, testOrg, testGroup.String(), tagID, "3EB0"+strings.Repeat("A", 18)), refuse, "answered")
	if len(*posts) != 1 {
		t.Errorf("%d posts", len(*posts))
	}
	// After a restart the memory is empty. WhatsApp can give the message again,
	// and the mark in the store still holds.
	b.shutdown()
	next := newControlBench(t, newDoor(t, 200), 2)
	next.cfg.stateDir = b.cfg.stateDir
	next.load()
	eventually(t, "a connect", func() bool { return next.fake(t, testOrg).did() == "connect" })
	next.on(t, testOrg, &events.Connected{})
	wants(t, "after a restart", next.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "no_message")
	again := readyAgain(t, next)
	wants(t, "given again", next.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "answered")
	if len(*again) != 0 {
		t.Errorf("a second post after a restart")
	}
}

func readyAgain(t *testing.T, b *controlBench) *[]sent {
	t.Helper()
	posts := &[]sent{}
	fake := b.fake(t, testOrg)
	fake.mu.Lock()
	fake.groups = []*types.GroupInfo{{JID: testGroup}}
	fake.send = func(context.Context, types.JID, *waE2E.Message, []whatsmeow.SendRequestExtra) (whatsmeow.SendResponse, error) {
		*posts = append(*posts, sent{})
		return whatsmeow.SendResponse{}, nil
	}
	fake.mu.Unlock()
	b.device(t, testOrg).relay.heard.keep(testGroup.String(), message{
		ID: tagID, SenderID: "300000000000001@lid", SentAt: time.Now().UTC().Format(time.RFC3339),
	}, time.Now())
	return posts
}

func TestOnlyAMessageOfTheGroupThatThisDeviceReadGetsAnAnswer(t *testing.T) {
	b, posts := answerBench(t)
	fake := b.fake(t, testOrg)
	other := "120363000000000009@g.us"
	wants(t, "an id that nobody sent", b.ask(t, testOrg, testGroup.String(), "3AAA0000000000000009", askID), refuse, "no_message")
	wants(t, "the message of another group", b.ask(t, testOrg, other, tagID, askID), refuse, "no_message")
	wants(t, "another org", b.ask(t, otherOrg, testGroup.String(), tagID, askID), refuse, "not_connected")

	fake.mu.Lock()
	fake.groups = nil
	fake.mu.Unlock()
	wants(t, "a group that the number left", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "not_in_group")
	fake.mu.Lock()
	fake.groups = []*types.GroupInfo{{JID: testGroup, GroupEphemeral: types.GroupEphemeral{IsEphemeral: true}}}
	fake.mu.Unlock()
	wants(t, "a group with a timer", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "stopped")
	fake.mu.Lock()
	fake.groups, fake.groupsErr = nil, errors.New("no answer")
	fake.mu.Unlock()
	wants(t, "no list of the groups", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "not_connected")
	fake.mu.Lock()
	fake.groups, fake.groupsErr = []*types.GroupInfo{{JID: testGroup}}, nil
	fake.mu.Unlock()

	r := b.device(t, testOrg).relay
	r.groups.Lock()
	r.stopped[testGroup.String()] = true
	r.groups.Unlock()
	wants(t, "a group that asked for privacy", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "stopped")
	r.groups.Lock()
	delete(r.stopped, testGroup.String())
	r.groups.Unlock()

	r.answering.Lock()
	wants(t, "a device that is busy", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "busy")
	r.answering.Unlock()

	b.now = func() time.Time { return time.Now().Add(heardFor + time.Minute) }
	wants(t, "sixteen minutes later", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "too_old")
	b.now = time.Now

	// The sender deletes the message.
	b.on(t, testOrg, &events.Message{
		Info: tagAt("3AAA0000000000000002", time.Now()).Info,
		Message: &waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{
			Type: waE2E.ProtocolMessage_REVOKE.Enum(), Key: keyOf(tagID),
		}},
	})
	wants(t, "a deleted message", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "no_message")
	b.on(t, testOrg, &events.Disconnected{})
	wants(t, "a device that is away", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "not_connected")
	if len(*posts) != 0 {
		t.Errorf("%d posts", len(*posts))
	}
}

// The clock is the send time, so a message that comes late gets no answer. The
// gateway stores nothing of a group that is not linked, and then the service
// remembers nothing.
func TestAnOldMessageAndAGroupThatIsNotLinkedGetNoAnswer(t *testing.T) {
	b, _ := answerBench(t)
	late := "3AAA0000000000000003"
	list := &b.device(t, testOrg).relay.heard
	list.keep(testGroup.String(), message{ID: late, SenderID: "300000000000001@lid", SentAt: time.Now().Add(-heardFor - time.Minute).UTC().Format(time.RFC3339)}, time.Now())
	wants(t, "a late message", b.ask(t, testOrg, testGroup.String(), late, askID), refuse, "no_message")
	notStored := "3AAA0000000000000004"
	b.on(t, testOrg, tagAt(notStored, time.Now()))
	wants(t, "a message that the gateway did not store", b.ask(t, testOrg, testGroup.String(), notStored, askID), refuse, "no_message")
}

func TestTheMemoryKeepsTheFirstMessageAndItsLimit(t *testing.T) {
	var l heardList
	now := time.Now()
	one := func(id, sender string) message {
		return message{ID: id, SenderID: sender, SentAt: now.UTC().Format(time.RFC3339)}
	}
	l.keep("g", one("a", "300000000000001@lid"), now)
	l.keep("g", one("a", "300000000000002@lid"), now)
	if h, ok := l.find("g", "a"); !ok || h.sender.User != "300000000000001" {
		t.Errorf("the second sender of an id won: %v %v", h, ok)
	}
	l.drop("g", "a")
	l.keep("g", one("b", "300000000000001@lid"), now)
	l.keep("g", one("a", "300000000000002@lid"), now)
	if _, ok := l.find("g", "a"); ok {
		t.Error("a deleted message came back")
	}
	for i := range maxHeard + 10 {
		l.keep("g", one("m"+strings.Repeat("x", i%7)+time.Duration(i).String(), "300000000000001@lid"), now)
	}
	if len(l.have) > maxHeard || len(l.line) > maxHeard {
		t.Errorf("%d messages, %d in the line", len(l.have), len(l.line))
	}
}

// WhatsApp may have taken a message whose answer did not come. So it is not
// sent, and nothing sends it again.
func TestAFaultOfTheSendIsUnsure(t *testing.T) {
	b, _ := answerBench(t)
	fake := b.fake(t, testOrg)
	fake.mu.Lock()
	fake.send = func(context.Context, types.JID, *waE2E.Message, []whatsmeow.SendRequestExtra) (whatsmeow.SendResponse, error) {
		return whatsmeow.SendResponse{}, whatsmeow.ErrMessageTimedOut
	}
	fake.mu.Unlock()
	wants(t, "a time-out", b.ask(t, testOrg, testGroup.String(), tagID, askID), http.StatusBadGateway, "unsure")
	wants(t, "once more", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "answered")
	if n := strings.Count(fake.did(), "send"); n != 1 {
		t.Errorf("%d sends", n)
	}
}

func TestAStoreThatFailsPostsNothing(t *testing.T) {
	b, posts := answerBench(t)
	if _, err := b.device(t, testOrg).store.db.Exec(`DROP TABLE answered`); err != nil {
		t.Fatal(err)
	}
	wants(t, "no store", b.ask(t, testOrg, testGroup.String(), tagID, askID), refuse, "store")
	if len(*posts) != 0 {
		t.Error("it posted with no mark")
	}
}

func TestAMarkOutlivesALossOfPowerAndGoesAfterADay(t *testing.T) {
	b, _ := answerBench(t)
	s, ctx := b.device(t, testOrg).store, context.Background()
	var level int
	if err := s.db.QueryRow(`PRAGMA synchronous`).Scan(&level); err != nil || level != 2 {
		t.Errorf("synchronous is %d (%v), not FULL", level, err)
	}
	now := time.Now()
	for _, step := range []struct {
		at    time.Time
		first bool
	}{{now, true}, {now.Add(time.Hour), false}, {now.Add(answeredFor + time.Hour), true}} {
		if first, err := s.markAnswered(ctx, "g", "m", step.at); err != nil || first != step.first {
			t.Errorf("at %v: %v %v", step.at, first, err)
		}
	}
}

func TestARequestThatIsNotWholeGets401(t *testing.T) {
	b, posts := answerBench(t)
	group := testGroup.String()
	for name, body := range map[string]string{
		"nothing":            `{}`,
		"no group":           askFor("", tagID, askID, hello),
		"one person":         askFor("15550000002@s.whatsapp.net", tagID, askID, hello),
		"no message":         askFor(group, "", askID, hello),
		"no id":              askFor(group, tagID, "", hello),
		"an id of a person":  askFor(group, tagID, tagID, hello),
		"no text":            askFor(group, tagID, askID, " \n"),
		"a long text":        askFor(group, tagID, askID, strings.Repeat("é", maxAnswer+1)),
		"a field of its own": strings.Replace(askFor(group, tagID, askID, hello), "{", `{"mentions":["x"],`, 1),
		"two bodies":         askFor(group, tagID, askID, hello) + "{}",
	} {
		wants(t, name, b.callWith(t, pathAnswer, testOrg, body), http.StatusUnauthorized, "")
	}
	if len(*posts) != 0 {
		t.Errorf("%d posts", len(*posts))
	}
	if got := b.callWith(t, pathAnswer, testOrg, askFor(group, tagID, askID, strings.Repeat("é", maxAnswer))); got.status != 200 {
		t.Errorf("the longest text: %d", got.status)
	}
}

func TestTheAnswerLogIsQuiet(t *testing.T) {
	b, _ := answerBench(t)
	b.ask(t, testOrg, testGroup.String(), tagID, askID)
	b.ask(t, testOrg, testGroup.String(), tagID, askID)
	b.callWith(t, pathAnswer, testOrg, askFor(testGroup.String(), tagID, "x", hello))
	for _, secret := range []string{hello, tagID, askID, testGroup.User, "300000000000001"} {
		if strings.Contains(b.out.String(), secret) {
			t.Errorf("the log holds %q", secret)
		}
	}
}

func keyOf(id string) *waCommon.MessageKey {
	return &waCommon.MessageKey{ID: proto.String(id), RemoteJID: proto.String(testGroup.String())}
}
