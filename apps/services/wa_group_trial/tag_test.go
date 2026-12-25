package main

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types"
	"google.golang.org/protobuf/proto"
)

var (
	myPhone = types.JID{User: "15550000001", Device: 12, Server: types.DefaultUserServer}
	myLID   = types.JID{User: "200000000000002", Device: 12, Server: types.HiddenUserServer}
)

func naming(ids ...string) *waE2E.ContextInfo { return &waE2E.ContextInfo{MentionedJID: ids} }

func textWith(body string, about *waE2E.ContextInfo) *waE2E.Message {
	return &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{Text: proto.String(body), ContextInfo: about}}
}

func TestATagIsTheMentionOfThisDevice(t *testing.T) {
	mine := []types.JID{myPhone, myLID}
	all := naming()
	all.NonJIDMentions = proto.Uint32(1)
	for name, c := range map[string]struct {
		in   *waE2E.Message
		mine []types.JID
		want bool
	}{
		"the phone":              {textWith("@15550000001 hi", naming("15550000001@s.whatsapp.net")), mine, true},
		"the LID":                {textWith("@200000000000002 hi", naming("200000000000002@lid")), mine, true},
		"the second of two":      {textWith("hi", naming("919800000002@s.whatsapp.net", "200000000000002@lid")), mine, true},
		"the caption of a photo": {&waE2E.Message{ImageMessage: &waE2E.ImageMessage{ContextInfo: naming("200000000000002@lid")}}, mine, true},
		"another person":         {textWith("hi", naming("919800000002@s.whatsapp.net")), mine, false},
		"the text only":          {textOf("@15550000001 @Mira hi"), mine, false},
		"the text, no data":      {textWith("@15550000001 hi", naming()), mine, false},
		"everybody":              {textWith("@all hi", all), mine, false},
		// The digits of a LID are no phone, and the other way round.
		"my phone as a LID": {textWith("hi", naming("15550000001@lid")), mine, false},
		"my LID as a phone": {textWith("hi", naming("200000000000002@s.whatsapp.net")), mine, false},
		"a broken id":       {textWith("hi", naming("", "@", "@lid", "a.b.c@lid")), mine, false},
		"no LID yet":        {textWith("hi", naming("@lid", "")), []types.JID{myPhone, {}}, false},
		"no message":        {nil, mine, false},
	} {
		t.Run(name, func(t *testing.T) {
			if got := tagged(c.in, c.mine); got != c.want {
				t.Errorf("got %v, want %v", got, c.want)
			}
		})
	}
}

// The gateway of an older release refuses a field that it does not know. So a
// message with no tag has the bytes of before.
func TestNoTagAddsNoField(t *testing.T) {
	plain, err := json.Marshal(message{ID: "1", Op: "new"})
	if err != nil || strings.Contains(string(plain), "mentions_me") {
		t.Errorf("%s %v", plain, err)
	}
	with, err := json.Marshal(message{ID: "1", Op: "new", MentionsMe: true})
	if err != nil || !strings.HasSuffix(string(with), `,"mentions_me":true}`) {
		t.Errorf("%s %v", with, err)
	}
}

func TestTheRelaySendsTheTagAndNoList(t *testing.T) {
	d := newDoor(t, 200)
	b := newBench(t, d.URL)
	b.mine = func() []types.JID { return []types.JID{myPhone, myLID} }
	b.known = map[string]*groupFacts{testGroup.String(): {admins: map[string]bool{}}}
	about := naming("200000000000002@lid", "919800000009@s.whatsapp.net")
	if !b.onEvent(groupEvent(textWith("@200000000000002 hi", about))) ||
		!b.onEvent(groupEvent(textWith("hello", naming("919800000009@s.whatsapp.net")))) ||
		// An edit makes no tag, also when the new text names the device.
		!b.onEvent(groupEvent(edited(textWith("@200000000000002 now", about)))) {
		t.Fatal("a message was not taken")
	}
	got := d.got()
	if len(got) != 3 {
		t.Fatalf("%d batches", len(got))
	}
	for i, want := range []bool{true, false, false} {
		if got[i].Messages[0].MentionsMe != want {
			t.Errorf("message %d: %+v", i, got[i].Messages[0])
		}
		if raw, _ := json.Marshal(got[i]); strings.Contains(string(raw), "919800000009") {
			t.Errorf("message %d names the other person", i)
		}
	}
}

// A gateway that is rolled back alone refuses the field with a 422. The
// message then goes with no tag, and the line of the device does not wait.
func TestAnOlderGatewayGetsTheMessageWithNoTag(t *testing.T) {
	k := testKeys(t)
	var bodies []string
	always := false
	old := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		raw, _ := io.ReadAll(req.Body)
		signature := req.Header.Get("X-Metorite-Signature")
		plain, err := k.checkRequest(time.Now(), req.Header.Get("X-Metorite-Time"), req.URL.Path, testOrg, signature, raw)
		if err != nil {
			t.Error(err)
		}
		bodies = append(bodies, string(plain))
		if always || strings.Contains(string(plain), "mentions_me") {
			w.WriteHeader(http.StatusUnprocessableEntity)
			return
		}
		text := answerText(http.StatusOK, signature)
		sealed, err := k.sealBody([]byte(`{"stored":["1"]}`), text)
		if err != nil {
			t.Error(err)
		}
		w.Header().Set("X-Metorite-Answer", k.signText(text))
		_, _ = w.Write(sealed)
	}))
	defer old.Close()
	g := testGateway(t, old.URL)
	b := batch{Device: testOwnID, GroupID: testGroup.String(), Messages: []message{{ID: "1", Op: "new", MentionsMe: true}}}

	answer, said, code := g.ingest(context.Background(), testOrg, b)
	if answer != taken || code != "" || len(said.Stored) != 1 || len(bodies) != 2 {
		t.Fatalf("%v %q %+v, %d requests", answer, code, said, len(bodies))
	}
	if strings.Contains(bodies[1], "mentions_me") || !b.Messages[0].MentionsMe {
		t.Error("the second request has the tag, or the batch that waits lost it")
	}

	// A 422 for another cause still holds the message, and nothing loops.
	always, bodies = true, nil
	if answer, _, code := g.ingest(context.Background(), testOrg, b); answer != notTaken || code != "gateway_422" || len(bodies) != 2 {
		t.Errorf("%v %q, %d requests", answer, code, len(bodies))
	}
	bodies = nil
	b.Messages[0].MentionsMe = false
	if answer, _, _ := g.ingest(context.Background(), testOrg, b); answer != notTaken || len(bodies) != 1 {
		t.Errorf("a message with no tag went %d times", len(bodies))
	}
}
