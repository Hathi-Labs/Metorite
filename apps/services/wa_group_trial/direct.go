package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"regexp"
	"slices"
	"strings"
	"sync"
	"sync/atomic"
	"time"
	"unicode"
	"unicode/utf8"

	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
)

// The direct messages of the company number and its own team (WN-10, D286,
// team_chats.md section 7.12.8). Nothing here runs before an admin turned the
// sending on: with no mark `direct_on` in the store of the device, each direct
// message is dropped as before, and each send is refused.
//
// This file holds its own rules, so a fault or a break-in of the gateway cannot
// make the number write to a stranger:
//
//   - A direct message goes to the gateway only when it is a link message, or
//     when its sender is on the list of the linked people of this device. The
//     text of each other one goes nowhere: no store of ours, no state file, no log.
//     While the link message of a person waits for the gateway, the next texts of
//     that person wait in memory too. They go on only when the link worked.
//   - A person comes on that list only after a link message that the person sent
//     to this number, and that the gateway took. A send goes to a person of the
//     list only, at the address that the person wrote from.
//   - One id sends once. Its mark goes into the store BEFORE the send, and the
//     limits count the marks. So they hold after a restart too.
//
// A refusal before the mark is a 409, and nothing was sent. After the mark each
// fault is a 502 `unsure`, as in send.go. The gateway never asks again.

const (
	directPath = "/internal/team-chats/direct"

	pathDirect     = "/v2/direct"
	pathDirectMode = "/v2/direct-mode"

	kindNudge  = "nudge"
	kindAnswer = "answer"
	kindLink   = "link"
	kindText   = "text"

	oneDay       = 24 * time.Hour
	sentFor      = 30 * oneDay      // an id is known for this long
	nudgeGap     = 20 * time.Second // after the send before it
	answerGap    = 3 * time.Second
	deviceSends  = 300 // of one device in a day
	deviceNudges = 60
	personSends  = 60 // to one person in a day
	personNudges = 8

	personTries = 5 // link messages of one person in an hour
	deviceTries = 60

	firstTry   = 3 * time.Second // of a direct message, before it waits beside the line
	lockWait   = 2 * time.Second
	maxWaiting = 200       // direct messages that wait for the gateway, for one device
	hisWaiting = 20        // the same for one person, so nobody fills the line of the others
	waitingFor = time.Hour // then the service gives a message up
)

var (
	directID  = regexp.MustCompile(`^3EB0[0-9A-F]{18}$`)
	phoneText = regexp.MustCompile(`^[1-9][0-9]{5,19}$`)
	// The spaces are the ones of the bot, which reads each Unicode space.
	linkText = regexp.MustCompile(`(?is)^[\s\v\p{Z}\x{85}]*link[\s\v\p{Z}\x{85}]*me[\s\v\p{Z}\x{85}]*:(.*)$`)
	// linkCode is the code of a link message with no space and no hyphen, in
	// upper case. The gateway reads O, I and L as digits, so they pass here.
	linkCode = regexp.MustCompile(`^[0-9A-TV-Z]{10}$`)
)

// directBody is the plain body of the direct door (direct.schema.json).
type directBody struct {
	Device    string `json:"device"`
	ID        string `json:"id"`
	Kind      string `json:"kind"` // link or text
	SentAt    string `json:"sent_at"`
	SenderID  string `json:"sender_id"` // the LID when WhatsApp gave one
	Phone     string `json:"phone"`
	Text      string `json:"text"`
	Forwarded bool   `json:"forwarded"`
	ReplyToID string `json:"reply_to_id,omitempty"` // the message of this chat that it answers

	address types.JID // where an answer goes
	wrote   time.Time // when the person sent it, as WhatsApp says
	since   time.Time // when this process got it
}

// directAnswer is what the door says of the sender (direct_answer.schema.json).
type directAnswer struct {
	Person string `json:"person"` // linked or none
}

// directAsk is the plain body of /v2/direct (direct_send.schema.json).
type directAsk struct {
	To   string `json:"to"` // the phone of a linked person, in digits
	ID   string `json:"id"` // the gateway chose it
	Kind string `json:"kind"`
	Text string `json:"text"`
}

// directSent is the answer of a send that WhatsApp took (direct_sent.schema.json).
type directSent struct {
	SentAt string `json:"sent_at"`
}

// directMode is the body and the answer of /v2/direct-mode (direct_mode.schema.json).
type directMode struct {
	On *bool `json:"on"`
}

// oneObject reads one JSON object that holds no other field.
func oneObject(plain []byte, into any) bool {
	d := json.NewDecoder(bytes.NewReader(plain))
	d.DisallowUnknownFields()
	return d.Decode(into) == nil && d.Decode(&struct{}{}) == io.EOF
}

// directAskOf reads a request. It never cuts a text: a longer one is refused.
func directAskOf(plain []byte) (directAsk, bool) {
	var ask directAsk
	if !oneObject(plain, &ask) || !phoneText.MatchString(ask.To) || !directID.MatchString(ask.ID) ||
		(ask.Kind != kindNudge && ask.Kind != kindAnswer) ||
		strings.TrimSpace(ask.Text) == "" || strings.Contains(ask.Text, "\x00") ||
		utf8.RuneCountInString(ask.Text) > maxAnswer {
		return directAsk{}, false
	}
	return ask, true
}

func directModeOf(plain []byte) (bool, bool) {
	var ask directMode
	if !oneObject(plain, &ask) || ask.On == nil {
		return false, false
	}
	return *ask.On, true
}

// isLinkText says whether a whole text is "Link me:" with a code of the right shape.
func isLinkText(text string) bool {
	found := linkText.FindStringSubmatch(text)
	if found == nil {
		return false
	}
	return linkCode.MatchString(strings.ToUpper(strings.Map(func(c rune) rune {
		if c == '-' || unicode.IsSpace(c) {
			return -1
		}
		return c
	}, found[1])))
}

// directOf reads one direct message of another person. False: it is none, or it
// is of a kind that never passes. A timer does not matter here, because a
// member whose chats all have one must still be able to say STOP.
func directOf(e *events.Message) (directBody, bool) {
	chat, sender := e.Info.Chat.ToNonAD(), e.Info.Sender.ToNonAD()
	if (chat.Server != types.DefaultUserServer && chat.Server != types.HiddenUserServer) ||
		chat != sender || chat.User == "" || e.Info.IsFromMe || e.Info.IsGroup || sender.IsBot() {
		return directBody{}, false
	}
	m := e.Message
	if m.GetProtocolMessage() != nil || e.IsEdit || e.IsViewOnce || viewOnce(m) {
		return directBody{}, false
	}
	text := m.GetConversation()
	if text == "" {
		text = m.GetExtendedTextMessage().GetText()
	}
	out := directBody{
		ID: clean(e.Info.ID, maxLabel), Kind: kindText,
		SentAt: e.Info.Timestamp.UTC().Format(time.RFC3339),
		Phone:  phoneOf(e.Info.Sender, e.Info.SenderAlt), Text: clean(text, maxBody),
		Forwarded: contextInfoOf(m).GetIsForwarded(), address: sender, wrote: e.Info.Timestamp,
	}
	// whatsmeow sends to a LID through the session that it has. For a phone it
	// first looks for the LID, and may ask WhatsApp who the phone is.
	if alt := e.Info.SenderAlt.ToNonAD(); sender.Server != types.HiddenUserServer &&
		alt.Server == types.HiddenUserServer && alt.User != "" {
		out.address = alt
	}
	out.SenderID = clean(out.address.String(), maxLabel)
	// A reply may quote another chat, such as a group. That id is not ours.
	about := contextInfoOf(m)
	if at := about.GetRemoteJID(); at == "" || at == e.Info.Chat.String() {
		out.ReplyToID = clean(about.GetStanzaID(), maxLabel)
	}
	if out.ID == "" || strings.TrimSpace(out.Text) == "" {
		return directBody{}, false
	}
	if isLinkText(out.Text) {
		if out.Forwarded { // another person wrote it
			return directBody{}, false
		}
		out.Kind = kindLink
	}
	return out, true
}

// directLine is what one device holds for its direct messages.
type directLine struct {
	on atomic.Bool // the mark `direct_on` of the store

	// busy covers one send, or one message on its way to the gateway. So the
	// answer to a link message never comes before its person is on the list.
	busy sync.Mutex

	modes sync.Mutex // one change of the mark at a time, in the store and in `on`

	mu      sync.Mutex
	waiting []directBody // the gateway did not take them, oldest first
	running bool         // a goroutine tries them again
	tries   []linkTry    // the link messages of the last hour
}

type linkTry struct {
	who types.JID
	at  time.Time
}

// mayTry says whether one more link message of a person may go. It stops a
// stranger who guesses codes, and it keeps nothing of a refused one.
func (l *directLine) mayTry(who types.JID, now time.Time) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	recent, his := l.tries[:0], 0
	for _, t := range l.tries {
		if now.Sub(t.at) < time.Hour {
			recent = append(recent, t)
			if t.who == who {
				his++
			}
		}
	}
	l.tries = recent
	if len(recent) >= deviceTries || his >= personTries {
		return false
	}
	l.tries = append(l.tries, linkTry{who, now})
	return true
}

// onDirect gives one direct message to the gateway, or drops it. It answers
// false when WhatsApp must keep the message.
//
// whatsmeow gives us one message at a time, so a message of a group waits while
// this runs. So the first try is short, and nothing here holds the device or
// counts as a break. A panic drops this one message only.
func (r *relay) onDirect(one directBody) (ok bool) {
	defer func() {
		if recover() != nil {
			r.state.failed("direct_panic")
			ok = true
		}
	}()
	one.since = time.Now()
	switch {
	case one.Kind != kindLink:
		// The link of this person may wait for the gateway. Then this text waits
		// behind it, or a STOP right after the link would be lost. This check
		// comes first: a link leaves the line only when its person is on the list.
		if r.direct.linkWaits(one.address) {
			r.waitDirect(one)
			return false
		}
		known, err := r.isListed(&one)
		if err != nil {
			return false
		}
		if !known {
			r.state.dropped(dropDirect)
			return true
		}
	case one.address.Server != types.HiddenUserServer || !phoneText.MatchString(one.Phone):
		// A link needs both. The LID says who the person is, because a phone can
		// get a new holder. The phone is what the gateway links.
		r.state.failed("direct_half_known")
		r.state.dropped(dropDirect)
		return true
	case !r.direct.mayTry(one.address, time.Now()):
		r.state.dropped(dropDirect)
		return true
	}
	// Older messages of the line go first. A greeting that did not go yet may be
	// slow, so it runs beside this handler too.
	if !r.direct.mustWait() && r.isGreeted() && r.direct.lockFor(lockWait) {
		ctx, cancel := context.WithTimeout(r.ctx, firstTry)
		defer cancel()
		if r.giveLocked(ctx, one) {
			return true
		}
	}
	r.waitDirect(one)
	return false
}

// isListed says whether the sender is on the list, and takes the phone that this
// address linked with.
func (r *relay) isListed(one *directBody) (bool, error) {
	phone, err := r.store.directPerson(r.ctx, one.address.String())
	if err != nil {
		r.state.failed("store")
		return false, err
	}
	one.Phone = phone
	return phone != "", nil
}

// giveLocked is giveDirect for a caller that holds direct.busy. It frees the
// lock, also after a panic.
func (r *relay) giveLocked(ctx context.Context, one directBody) bool {
	defer r.direct.busy.Unlock()
	return r.giveDirect(ctx, one)
}

// linkWaits says whether a link message of this person waits.
func (l *directLine) linkWaits(who types.JID) bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	return slices.ContainsFunc(l.waiting, func(w directBody) bool { return w.Kind == kindLink && w.address == who })
}

// mustWait says whether older messages wait.
func (l *directLine) mustWait() bool {
	l.mu.Lock()
	defer l.mu.Unlock()
	return len(l.waiting) > 0
}

// lockFor takes the lock when it gets free in this time. A send may hold it for
// answerWait, and a message of a group must not wait that long.
func (l *directLine) lockFor(wait time.Duration) bool {
	for end := time.Now().Add(wait); ; time.Sleep(20 * time.Millisecond) {
		if l.busy.TryLock() {
			return true
		}
		if time.Now().After(end) {
			return false
		}
	}
}

func (r *relay) isGreeted() bool {
	r.who.Lock()
	defer r.who.Unlock()
	return r.greeted
}

// giveDirect gives one message to the gateway, and keeps or forgets its
// sender. False: the gateway did not take it. The caller holds direct.busy.
func (r *relay) giveDirect(ctx context.Context, one directBody) bool {
	one.Device = r.deviceJID()
	answer, plain, code := r.gateway.send(ctx, r.gateway.http, maxRequest, directPath, r.org, one)
	switch {
	case answer == notWanted:
		r.state.dropped(dropDirect)
		return true
	case code == "gateway_400" || code == "gateway_413" || code == "gateway_422":
		// This gateway never takes this message, so it must not stop the line.
		r.state.notTaken(code)
		return true
	case answer == notTaken:
		r.state.notTaken(code)
		return false
	}
	var said directAnswer
	if json.Unmarshal(plain, &said) != nil || (said.Person != "linked" && said.Person != "none") {
		r.state.notTaken("direct_unreadable")
		return false
	}
	var err error
	if said.Person == "linked" {
		err = r.store.keepDirectPerson(ctx, one.address.String(), one.Phone, earlier(one.wrote, time.Now()))
	} else {
		err = r.store.dropDirectPerson(ctx, one.address.String())
	}
	if err != nil {
		r.state.failed("store")
		return false
	}
	return true
}

// earlier keeps a wrong clock of WhatsApp out of the future.
func earlier(a, b time.Time) time.Time {
	if a.Before(b) {
		return a
	}
	return b
}

// retryOne tries one message that waits, after the greeting of this device. True
// takes it out of the line, also after a panic, so it cannot stop the others.
func (r *relay) retryOne(one directBody) (done bool) {
	defer func() {
		if recover() != nil {
			r.state.failed("direct_panic")
			done = true
		}
	}()
	switch r.greet() {
	case notTaken:
		return false
	case notWanted:
		r.state.dropped(dropDirect)
		return true
	}
	r.direct.busy.Lock()
	defer r.direct.busy.Unlock()
	if one.Kind != kindLink {
		// The list can be another one now: a link before this text came, or ended.
		known, err := r.isListed(&one)
		if err != nil {
			return false
		}
		if !known {
			r.state.dropped(dropDirect)
			return true
		}
	}
	return r.giveDirect(r.ctx, one)
}

// waitDirect keeps one message in memory, and tries it again beside the line of
// the groups. This code never disconnects the device for a fault of this door.
// Nobody acknowledged the message, so WhatsApp can give it again after a new
// connection, and later than a newer one. So the gateway drops an id that it
// had before, and it orders STOP and START by `sent_at`.
func (r *relay) waitDirect(one directBody) {
	r.direct.mu.Lock()
	defer r.direct.mu.Unlock()
	his := 0
	for _, w := range r.direct.waiting {
		if w.address == one.address {
			his++
			if w.ID == one.ID {
				return // WhatsApp gave it again after a new connection
			}
		}
	}
	if len(r.direct.waiting) >= maxWaiting || his >= hisWaiting {
		r.state.failed("direct_full")
		return
	}
	r.direct.waiting = append(r.direct.waiting, one)
	if !r.direct.running {
		r.direct.running = true
		go safely(r.log, r.retryDirect)
	}
}

// firstOf gives the oldest message that waits, and how many it gave up: each one
// that is too old, or all of them when the mark is off. With none left, the
// goroutine of the line ends, and only this function says so.
func (l *directLine) firstOf(now time.Time) (next directBody, gone int, ok bool) {
	l.mu.Lock()
	defer l.mu.Unlock()
	before := len(l.waiting)
	l.waiting = slices.DeleteFunc(l.waiting, func(w directBody) bool {
		return !l.on.Load() || now.Sub(w.since) > waitingFor
	})
	gone = before - len(l.waiting)
	if len(l.waiting) == 0 {
		l.running = false
		return directBody{}, gone, false
	}
	return l.waiting[0], gone, true
}

func (l *directLine) takeOut(one directBody) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.waiting = slices.DeleteFunc(l.waiting, func(w directBody) bool { return w.ID == one.ID && w.address == one.address })
}

// retryDirect is the one goroutine of the line. A long outage never makes a
// newer message wait for the long pause of the one before it.
func (r *relay) retryDirect() {
	for try := 0; ; try++ {
		next, gone, ok := r.direct.firstOf(time.Now())
		for range gone {
			r.state.failed("direct_given_up")
		}
		if !ok {
			return
		}
		if gone > 0 {
			try = 0
		}
		select {
		case <-r.ctx.Done():
			return
		case <-time.After(r.pause(try)):
		}
		if r.direct.on.Load() && r.retryOne(next) {
			r.direct.takeOut(next)
			try = -1
		}
	}
}

// paired gives the running device of one org, or nothing.
func (f *fleet) paired(org string) (linkedDevice, *relay, *sessionStore, bool) {
	f.mu.Lock()
	d := f.devices[org]
	f.mu.Unlock()
	if d == nil {
		return nil, nil, nil, false
	}
	d.mu.Lock()
	defer d.mu.Unlock()
	return d.client, d.relay, d.store, d.phase == phaseRunning && d.client != nil && d.relay != nil && d.store != nil
}

// setDirectMode sets or takes away the mark `direct_on` of the device of one org.
// A stopped device has no open store, so it gets a refusal. The gateway sends the
// mode again after each `connected`.
func (f *fleet) setDirectMode(ctx context.Context, org string, on bool) (int, any) {
	_, r, s, ok := f.paired(org)
	if !ok {
		return refused("not_connected")
	}
	if !on {
		// Off holds at once, also when the store does not answer.
		r.direct.on.Store(false)
	}
	// An `on` beside this call can come after that line, so the last word of each
	// call is under the lock.
	r.direct.modes.Lock()
	defer r.direct.modes.Unlock()
	if !on {
		r.direct.on.Store(false)
	}
	if err := s.setDirectOn(ctx, on); err != nil {
		r.state.failed("store")
		return refused("store")
	}
	r.direct.on.Store(on)
	return http.StatusOK, directMode{On: &on}
}

// sendDirect sends one text to one linked person, or says why not. The org comes
// from the signed header, so the device is always the one of that org.
func (f *fleet) sendDirect(ctx context.Context, org string, ask directAsk) (int, any) {
	client, r, s, ok := f.paired(org)
	if !ok {
		return refused("not_connected")
	}
	if !r.state.isConnected() {
		return refused("not_connected")
	}
	if !r.direct.on.Load() {
		return refused("off")
	}
	if !r.direct.busy.TryLock() {
		return refused("busy")
	}
	defer r.direct.busy.Unlock()

	to, why, err := s.markDirect(ctx, ask.ID, ask.To, ask.Kind, f.now())
	if err != nil {
		r.state.failed("store")
		return refused("store")
	}
	if why != "" {
		return refused(why)
	}
	address, err := types.ParseJID(to)
	if err != nil || address.Server != types.HiddenUserServer {
		r.state.failed("store")
		return http.StatusBadGateway, errorBody{Error: "unsure"}
	}
	at, err := postDirect(ctx, client, address, ask)
	if err != nil {
		r.state.failed("direct_unsure")
		return http.StatusBadGateway, errorBody{Error: "unsure"}
	}
	return http.StatusOK, directSent{SentAt: at.UTC().Format(time.RFC3339)}
}
