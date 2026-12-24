package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"regexp"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	"go.mau.fi/whatsmeow/types"
)

// The one send of this service (FO-71b part 3, whatsapp_assistant_channel.md
// section 19.3). The gateway asks for it, and this file holds its own rules, so
// a fault or a break-in of the gateway cannot make the service post freely:
//
//   - It answers a message that this device read, and nothing else. The message
//     is of the group that the request names, and a person sent it in the last 15
//     minutes. The memory of those messages is empty after a restart.
//   - One message gets one answer at most. The mark goes into the store of the
//     device BEFORE the send, so a second request posts nothing, also after a
//     restart.
//   - One answer at a time for one device. A device that is busy refuses at once,
//     so no answer waits here and leaves after the gateway gave up.
//
// A refusal before the mark is a 409, and nothing was posted. After the mark no
// one can say if WhatsApp took a message whose answer did not come, so each fault
// is a 502 `unsure`. The gateway never asks again.

const (
	pathAnswer = "/v2/answer"

	answerWait  = 14 * time.Second // the control client waits 15 seconds
	heardFor    = 15 * time.Minute
	maxHeard    = 5000 // messages in the memory of one device
	maxAnswer   = 4096 // characters. contract/v2/answer_request.schema.json
	answeredFor = 24 * time.Hour
)

var answerID = regexp.MustCompile(`^3EB0[0-9A-F]{18}$`)

// answerAsk is the plain body of /v2/answer (answer_request.schema.json).
type answerAsk struct {
	Group string `json:"group"`
	To    string `json:"to"` // the message that Mira answers
	ID    string `json:"id"` // the id of the answer. The gateway chose it
	Text  string `json:"text"`

	group types.JID
}

// answerBody is the answer of a post that WhatsApp took (answer.schema.json).
type answerBody struct {
	SentAt   string `json:"sent_at"`
	SenderID string `json:"sender_id"`
}

// answerOf reads a request. It never cuts a text: a longer one is refused.
func answerOf(plain []byte) (answerAsk, bool) {
	var ask answerAsk
	d := json.NewDecoder(bytes.NewReader(plain))
	d.DisallowUnknownFields()
	if d.Decode(&ask) != nil || d.Decode(&struct{}{}) != io.EOF {
		return answerAsk{}, false
	}
	group, err := types.ParseJID(ask.Group)
	if err != nil || group.User == "" || group.Server != types.GroupServer ||
		ask.To == "" || ask.To != clean(ask.To, maxLabel) || !answerID.MatchString(ask.ID) ||
		strings.TrimSpace(ask.Text) == "" || strings.Contains(ask.Text, "\x00") ||
		utf8.RuneCountInString(ask.Text) > maxAnswer {
		return answerAsk{}, false
	}
	ask.group = group
	return ask, true
}

// heard is one message that this device read, and that the gateway stored.
type heard struct {
	sender types.JID
	at     time.Time
	gone   bool // somebody deleted it
}

type heardKey struct{ group, id string }

// heardList is the memory of one device. It lives in this process only.
type heardList struct {
	mu   sync.Mutex
	have map[heardKey]heard
	line []heardKey // oldest first
}

// keep adds a message. The client of a sender chooses the id of a message, so
// the first one with an id stays, and a later one changes nothing.
func (l *heardList) keep(group string, m message, now time.Time) {
	sender, err := types.ParseJID(m.SenderID)
	at, badTime := time.Parse(time.RFC3339, m.SentAt)
	if err != nil || badTime != nil || now.Sub(at) > heardFor {
		return
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	key := heardKey{group, m.ID}
	if _, ok := l.have[key]; ok {
		return
	}
	if l.have == nil {
		l.have = map[heardKey]heard{}
	}
	for len(l.line) > 0 {
		first := l.line[0]
		if old, ok := l.have[first]; ok && len(l.line) < maxHeard && now.Sub(old.at) <= heardFor {
			break
		}
		delete(l.have, first)
		l.line = l.line[1:]
	}
	l.have[key] = heard{sender: sender, at: at}
	l.line = append(l.line, key)
}

// drop forgets a message that somebody deleted. Its place in the line stays, so
// the same id cannot come back in this time.
func (l *heardList) drop(group, id string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	if h, ok := l.have[heardKey{group, id}]; ok {
		l.have[heardKey{group, id}] = heard{at: h.at, gone: true}
	}
}

func (l *heardList) find(group, id string) (heard, bool) {
	l.mu.Lock()
	defer l.mu.Unlock()
	h, ok := l.have[heardKey{group, id}]
	return h, ok && !h.gone
}

// remember keeps each new message of a batch that the gateway stored, and
// forgets each one that a delete names. A group that is not linked stores
// nothing, so it gets no answer.
func (r *relay) remember(b batch, said stored) {
	for _, m := range b.Messages {
		switch m.Op {
		case "delete":
			r.heard.drop(b.GroupID, m.TargetID)
		case "new":
			for _, id := range said.Stored {
				if id == m.ID {
					r.heard.keep(b.GroupID, m, time.Now())
				}
			}
		}
	}
}

func refused(why string) (int, any) { return http.StatusConflict, errorBody{Error: why} }

// answer posts one answer for one org, or says why not. The org comes from the
// signed header, so the device is always the one of that org.
func (f *fleet) answer(ctx context.Context, org string, ask answerAsk) (int, any) {
	f.mu.Lock()
	d := f.devices[org]
	f.mu.Unlock()
	if d == nil {
		return refused("not_connected")
	}
	d.mu.Lock()
	client, r, s, p := d.client, d.relay, d.store, d.phase
	d.mu.Unlock()
	if p != phaseRunning || client == nil || r == nil || s == nil || !r.state.isConnected() {
		return refused("not_connected")
	}
	if !r.answering.TryLock() {
		return refused("busy")
	}
	defer r.answering.Unlock()

	to, ok := r.heard.find(ask.group.String(), ask.To)
	if !ok {
		return refused("no_message")
	}
	if f.now().Sub(to.at) > heardFor {
		return refused("too_old")
	}
	all, err := client.GetJoinedGroups(ctx)
	if err != nil {
		return refused("not_connected")
	}
	var facts *groupFacts
	for _, g := range all {
		if g.JID == ask.group {
			facts = factsOf(g)
		}
	}
	if facts == nil {
		return refused("not_in_group")
	}
	if facts.timer || r.isStopped(ask.group.String()) {
		return refused("stopped")
	}
	first, err := s.markAnswered(ctx, ask.group.String(), ask.To, f.now())
	if err != nil {
		r.state.failed("store")
		return refused("store")
	}
	if !first {
		return refused("answered")
	}
	at, sender, err := postAnswer(ctx, client, ask, to.sender)
	if err != nil {
		r.state.failed("answer_unsure")
		return http.StatusBadGateway, errorBody{Error: "unsure"}
	}
	return http.StatusOK, answerBody{
		SentAt: at.UTC().Format(time.RFC3339), SenderID: clean(sender.ToNonAD().String(), maxLabel),
	}
}
