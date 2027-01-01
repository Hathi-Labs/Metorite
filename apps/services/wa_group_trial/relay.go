package main

import (
	"context"
	"log"
	"strconv"
	"sync"
	"time"

	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
)

const (
	firstPause = 5 * time.Second
	longPause  = 5 * time.Minute
	calmAfter  = 10 * time.Minute // a hold after this much calm starts at firstPause again
	maxBreaks  = 20               // lost connections in one hour
	// WhatsApp keeps a message for a linked device that is away for a short
	// time, so a shorter time away is no hole.
	minGap = 5 * time.Minute
)

// relay takes the events of one linked device, the device of one org. It
// gives each group message to the gateway with the header of that org, and it
// answers true only when the message needs no second try. whatsmeow
// acknowledges a message only after that answer.
//
// Each device has its own relay, its own line and its own lock. A hold, a
// panic or the end of one device touches no other device.
type relay struct {
	ctx     context.Context // ends with the device
	org     string
	device  linkedDevice
	gateway *gateway
	store   *sessionStore
	state   *state
	log     *log.Logger
	end     func(why string) // stops this device: logged_out, banned or disconnected
	pause   func(try int) time.Duration
	// onConnected tells the owner of the device that it is connected. A
	// pairing ends there.
	onConnected func()
	// nameOf reads the name of the number from the store of the device.
	nameOf func() string
	// mine gives the ids of this device: its phone JID and its LID. WhatsApp
	// can give the LID later than the pairing, so each message asks again.
	mine func() []types.JID

	heard     heardList  // the messages that Mira can answer (send.go)
	answering sync.Mutex // one answer at a time
	direct    directLine // the direct messages of the team (direct.go)

	who     sync.Mutex
	jid     string // the device JID, as "<phone>:<device>@s.whatsapp.net"
	name    string
	greeted bool // the gateway took `connected` of this connection

	mu      sync.Mutex
	held    []batch // deliveries that the gateway did not take, oldest first
	holding bool
	// back closes when WhatsApp is there again after a hold. It is nil when no
	// hold ran since the last connection.
	back     chan struct{}
	tries    int
	calmFrom time.Time
	breaks   []time.Time
	// awayFrom is the start of the time away from WhatsApp, or zero. At the
	// start it is the last time that the state file was saved.
	awayFrom time.Time

	groups  sync.Mutex
	known   map[string]*groupFacts // nil means "ask WhatsApp"
	stopped map[string]bool

	notesMu sync.Mutex
	notes   map[string]context.CancelFunc // the voice notes and the files that wait or run
	files   int                           // the files among them
	turn    chan struct{}                 // one entry for the one that runs
}

// groupFacts is what the service must know of a group before a message of it
// passes. WhatsApp gives both with the list of the groups.
type groupFacts struct {
	timer  bool
	admins map[string]bool // each id of each admin, with no device
}

func factsOf(g *types.GroupInfo) *groupFacts {
	f := &groupFacts{timer: g.IsEphemeral, admins: map[string]bool{}}
	for _, p := range g.Participants {
		if !p.IsAdmin && !p.IsSuperAdmin {
			continue
		}
		for _, id := range []types.JID{p.JID, p.LID, p.PhoneNumber} {
			if !id.IsEmpty() {
				f.admins[id.ToNonAD().String()] = true
			}
		}
	}
	return f
}

// isAdmin says whether a sender is an admin of the group. One person shows as
// a LID in one message and as a phone in the next, so each id counts.
func (f *groupFacts) isAdmin(ids ...types.JID) bool {
	for _, id := range ids {
		if !id.IsEmpty() && f.admins[id.ToNonAD().String()] {
			return true
		}
	}
	return false
}

func pauseFor(try int) time.Duration {
	return min(firstPause<<min(try, 10), longPause)
}

func (r *relay) onEvent(evt any) (ok bool) {
	// whatsmeow takes a panic here for a success, and acknowledges the message.
	// The panic stays in this device: it counts as a break, and many breaks
	// stop this device only.
	defer func() {
		if recover() != nil {
			r.state.failed("handler_panic")
			r.onBreak()
			ok = false
		}
	}()
	switch e := evt.(type) {
	case *events.Message:
		return r.onMessage(e)
	case *events.UndecryptableMessage:
		r.state.dropped(dropUnreadable)
		r.onUnreadable(e)
	case *events.GroupInfo:
		r.onGroupChange(e)
	case *events.JoinedGroup:
		r.setFacts(e.JID.String(), factsOf(&e.GroupInfo))
	case *events.PairSuccess:
		r.paired(e.ID.String())
	case *events.Connected:
		r.forgetGroups()
		r.endHold()
		r.state.connected(true)
		r.log.Print("a device connected")
		if r.onConnected != nil {
			r.onConnected()
		}
		if r.nameOf != nil {
			r.setName(r.nameOf())
		}
		r.greet()
		r.onBack()
	case *events.PushNameSetting:
		r.setName(e.Action.GetName())
		if r.state.isConnected() {
			r.greet()
		}
	case *events.Disconnected:
		r.state.connected(false)
		r.markAway()
		r.onBreak()
	case events.PermanentDisconnect:
		r.state.connected(false)
		r.state.failed(endCode(e))
		r.log.Print("WhatsApp ended the link of a device: ", endCode(e))
		r.end(endKind(e))
	}
	return true
}

// endKind is the wa-event of a permanent end.
func endKind(e events.PermanentDisconnect) string {
	switch e.(type) {
	case *events.LoggedOut:
		return "logged_out"
	case *events.TemporaryBan:
		return "banned"
	}
	return "disconnected"
}

// paired keeps the JID of a new device, and tells the gateway first (rule 10).
func (r *relay) paired(jid string) {
	r.who.Lock()
	r.jid, r.greeted = jid, false
	r.who.Unlock()
	r.state.announce(false)
	// whatsmeow waits for this handler in the middle of the pairing, so the
	// call to the gateway runs beside it. The greeting of the first message
	// asks again when this one fails.
	go safely(r.log, func() { r.announce() })
}

func (r *relay) deviceJID() string {
	r.who.Lock()
	defer r.who.Unlock()
	return r.jid
}

// setName keeps the name of the number. A new name is sent again with
// `connected`.
func (r *relay) setName(name string) {
	name = clean(name, maxName)
	r.who.Lock()
	defer r.who.Unlock()
	if name != "" && name != r.name {
		r.name, r.greeted = name, false
	}
}

// announce sends `paired` once for each device. The gateway stores the JID of
// the device then. A signed 404 says that the door is off for this org, and
// the next message asks again.
func (r *relay) announce() verdict {
	jid := r.deviceJID()
	if jid == "" {
		return notTaken
	}
	if r.state.isAnnounced() {
		return taken
	}
	answer, code := r.gateway.post(r.ctx, eventPath, r.org, deviceEvent{Device: jid, Event: "paired"})
	switch answer {
	case taken:
		r.state.announce(true)
	case notTaken:
		r.state.notTaken(code)
	}
	return answer
}

// greet makes sure that the gateway knows this device and this connection
// before a message of it goes (rule 10): `paired` first, then `connected`. A
// `connected` of an org with no device row makes the row, so a device of the
// old layout (`adopt`) passes the same way.
func (r *relay) greet() verdict {
	r.who.Lock()
	jid, name, greeted := r.jid, r.name, r.greeted
	r.who.Unlock()
	if greeted {
		return taken
	}
	if answer := r.announce(); answer != taken {
		return answer
	}
	answer, code := r.gateway.post(r.ctx, eventPath, r.org, deviceEvent{Device: jid, Event: "connected", Name: name})
	switch answer {
	case taken:
		r.who.Lock()
		if r.jid == jid && r.name == name {
			r.greeted = true
		}
		r.who.Unlock()
	case notTaken:
		r.state.notTaken(code)
	}
	return answer
}

func endCode(e events.PermanentDisconnect) string {
	switch e := e.(type) {
	case *events.LoggedOut:
		return "whatsapp_logged_out"
	case *events.TemporaryBan:
		return "whatsapp_banned"
	case *events.StreamReplaced:
		return "whatsapp_replaced"
	case *events.ClientOutdated:
		return "whatsapp_client_outdated"
	case *events.ConnectFailure:
		return "whatsapp_refused_" + strconv.Itoa(int(e.Reason))
	}
	return "whatsapp_ended"
}

func (r *relay) onMessage(e *events.Message) bool {
	if r.direct.on.Load() {
		if one, ok := directOf(e); ok {
			return r.onDirect(one)
		}
	}
	group := e.Info.Chat.String()
	msg, reason := readMessage(r.openSecretEdit(e))
	if reason == dropPrivacy && !r.stop(group) {
		return false
	}
	if reason != keep {
		r.state.dropped(reason)
		return true
	}
	// A delete passes in a stopped group and in a group with a timer too: it
	// takes away a text that the gateway may hold from before.
	if msg.Op != "delete" && r.isStopped(group) {
		r.state.dropped(dropPrivacy)
		return true
	}
	facts, err := r.factsFor(group)
	if err != nil {
		return r.groupsUnknown()
	}
	if msg.Op == "delete" {
		msg.ByAdmin = facts.isAdmin(e.Info.Sender, e.Info.SenderAlt)
	} else if facts.timer {
		r.state.dropped(dropDisappearing)
		return true
	}
	if msg.Op == "new" && r.mine != nil {
		msg.MentionsMe = tagged(e.Message, r.mine())
	}
	b := batch{GroupID: group, Messages: []message{msg}}
	if msg.Op == "new" {
		switch msg.Kind {
		case "voice":
			b.note = noteOf(msg.ID, e.Message)
		case "media":
			b.note = fileOf(msg.ID, e.Message)
		}
	}
	return r.deliver(b)
}

// groupsUnknown keeps the message for WhatsApp to send again. It counts as a
// break, so a list that never comes stops this device (TR8).
func (r *relay) groupsUnknown() bool {
	r.state.notTaken("groups_unknown")
	r.onBreak()
	r.hold(nil)
	return false
}

// onUnreadable reports a group message that did not decrypt as a hole. The
// gateway may see the message later, when the sender sends it again.
func (r *relay) onUnreadable(e *events.UndecryptableMessage) {
	id := clean(e.Info.ID, maxLabel)
	if e.Info.Chat.Server != types.GroupServer || e.Info.IsFromMe || id == "" {
		return
	}
	// WhatsApp never gives these to a linked device, and never sends them
	// again. A gap for one would never close. A "hide" message is a reaction
	// or a vote, which the service drops anyway.
	if e.DecryptFailMode == events.DecryptFailHide || (e.IsUnavailable &&
		(e.UnavailableType == events.UnavailableTypeViewOnce || e.UnavailableType == events.UnavailableTypeSenderDrop)) {
		return
	}
	// No limit for each sender: a lost sender key fails each message of that
	// person for a while, and each one is a real hole. A flood of gaps costs
	// what a flood of text costs.
	if !r.mayReportGap(e.Info.Chat.String()) {
		return
	}
	at := e.Info.Timestamp.UTC().Format(time.RFC3339)
	r.report(batch{GroupID: e.Info.Chat.String(), Gap: &gap{Reason: "undecryptable", From: at, To: at, MessageID: id}})
}

// mayReportGap says whether an undecryptable gap of this group may go. A
// group that the service does not read gives none: a stopped group, and a
// group with a timer that the service knows of. It never asks WhatsApp here.
func (r *relay) mayReportGap(group string) bool {
	r.groups.Lock()
	defer r.groups.Unlock()
	return !r.stopped[group] && (r.known[group] == nil || !r.known[group].timer)
}

// markAway notes the start of a time away from WhatsApp, in memory and in the
// state file, so that a restart does not lose it.
func (r *relay) markAway() {
	r.mu.Lock()
	if r.awayFrom.IsZero() {
		r.awayFrom = time.Now()
	}
	from := r.awayFrom
	r.mu.Unlock()
	r.state.away(from)
}

// onBack reports a long time away as a hole of every group. The state file
// keeps the start until the gateway takes the gap.
func (r *relay) onBack() {
	r.settleAway(r.endAway())
}

// endAway ends the time away in memory, and gives its start.
func (r *relay) endAway() time.Time {
	r.mu.Lock()
	defer r.mu.Unlock()
	from := r.awayFrom
	r.awayFrom = time.Time{}
	return from
}

// settleAway reports a long time away, and forgets a short one.
func (r *relay) settleAway(from time.Time) {
	if from.IsZero() {
		return
	}
	stamp := from.UTC().Format(time.RFC3339)
	if now := time.Now(); now.Sub(from) >= minGap {
		r.report(batch{Gap: &gap{Reason: "offline", From: stamp, To: now.UTC().Format(time.RFC3339)}})
		return
	}
	// A Disconnected event may run beside this one (whatsmeow dispatches each
	// event in its own goroutine), so a newer time away may stand already.
	r.mu.Lock()
	next := r.awayFrom
	r.mu.Unlock()
	r.state.back(stamp, next)
}

// took counts an answer of the gateway, and acts on it. A taken gap of a time
// away ends that time in the state file.
func (r *relay) took(b batch, answer verdict, said stored) {
	r.count(answer)
	r.remember(b, said)
	r.onAnswer(b, said)
	if b.Gap != nil && b.Gap.Reason == "offline" {
		r.mu.Lock()
		next := r.awayFrom
		r.mu.Unlock()
		r.state.back(b.Gap.From, next)
	}
}

// report gives a gap to the gateway in the same line as the messages. No
// acknowledgement waits for it. A gap that the gateway does not take stays in
// the line until it does, and only a stop of the process loses it.
func (r *relay) report(b batch) {
	if r.keptForLater(b) {
		return
	}
	answer, said, code := r.send(b)
	if answer == notTaken {
		r.state.notTaken(code)
		r.hold(&b)
		return
	}
	r.took(b, answer, said)
}

// send gives one batch to the gateway, after the greeting of this device. A
// gateway that has not taken the greeting takes no message of the device.
func (r *relay) send(b batch) (verdict, stored, string) {
	if r.greet() == notTaken {
		return notTaken, stored{}, "not_greeted"
	}
	b.Device = r.deviceJID()
	return r.gateway.ingest(r.ctx, r.org, b)
}

// openSecretEdit turns a secret edit into an ordinary one. Newer clients may
// send an edit this way. LIVE: only a real group can prove the shape inside.
func (r *relay) openSecretEdit(e *events.Message) *events.Message {
	secret := e.Message.GetSecretEncryptedMessage()
	if secret.GetSecretEncType() != waE2E.SecretEncryptedMessage_MESSAGE_EDIT || whereFrom(e) != keep {
		return e
	}
	inner, err := r.device.DecryptSecretEncryptedMessage(r.ctx, e)
	if err != nil {
		return e
	}
	if wrapped := inner.GetEditedMessage().GetMessage(); wrapped != nil {
		inner = wrapped
	}
	if text := inner.GetProtocolMessage().GetEditedMessage(); text != nil {
		inner = text
	}
	open := *e
	open.Message = &waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{
		Type:          waE2E.ProtocolMessage_MESSAGE_EDIT.Enum(),
		Key:           secret.GetTargetMessageKey(),
		EditedMessage: inner,
	}}
	return &open
}

func (r *relay) deliver(b batch) bool {
	if r.keptForLater(b) {
		return false
	}
	answer, said, code := r.send(b)
	if answer == notTaken {
		r.state.notTaken(code)
		r.hold(&b)
		return false
	}
	r.took(b, answer, said)
	return true
}

func (r *relay) count(answer verdict) {
	if answer == notWanted {
		r.state.dropped(dropNotLinked)
	} else {
		r.state.delivered()
	}
}

// hold keeps a batch and leaves WhatsApp until the gateway answers. WhatsApp
// keeps each message that nobody acknowledged, and sends it again after the
// next connect (LIVE). So a message may reach the gateway twice. The hold is
// of this device only: the line of each other org moves on.
func (r *relay) hold(b *batch) {
	r.mu.Lock()
	defer r.mu.Unlock()
	if b != nil {
		r.held = append(r.held, *b)
	}
	if r.holding {
		return
	}
	r.holding = true
	if r.back == nil {
		r.back = make(chan struct{})
	}
	if time.Since(r.calmFrom) > calmAfter {
		r.tries = 0
	}
	go safely(r.log, r.waitForGateway)
}

// keptForLater adds a batch to a hold that runs already. One lock covers the
// question and the answer, so a hold that ends now cannot lose the batch.
func (r *relay) keptForLater(b batch) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.holding {
		r.held = append(r.held, b)
	}
	return r.holding
}

func (r *relay) waitForGateway() {
	r.device.Disconnect()
	r.markAway()
	r.state.connected(false)
	r.log.Print("the gateway did not take a message, so one device left WhatsApp and waits")
	for {
		wait := r.pause(r.tries)
		r.tries++
		select {
		case <-r.ctx.Done():
			return
		case <-time.After(wait):
		}
		if r.sendHeld() {
			break
		}
	}
	if r.ctx.Err() != nil {
		return
	}
	if err := r.device.Connect(); err != nil {
		r.state.failed("whatsapp_connect")
		r.end("disconnected")
	}
}

// endHold lets the voice notes and the files of a hold go. An event of the connection before
// the hold may come late, so a hold that still runs keeps them.
func (r *relay) endHold() {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.back != nil && !r.holding {
		close(r.back)
		r.back = nil
	}
}

// afterHold gives a channel that closes when WhatsApp is there again. It is
// nil when the note does not have to wait.
func (r *relay) afterHold() <-chan struct{} {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.back
}

// sendHeld gives the held batches to the gateway, and ends the hold when it
// took each one.
func (r *relay) sendHeld() bool {
	for {
		r.mu.Lock()
		if len(r.held) == 0 {
			r.holding, r.calmFrom = false, time.Now()
			r.mu.Unlock()
			return true
		}
		next := r.held[0]
		r.mu.Unlock()
		answer, said, code := r.send(next)
		if answer == notTaken {
			r.state.notTaken(code)
			r.state.save()
			return false
		}
		r.took(next, answer, said)
		r.mu.Lock()
		r.held = r.held[1:]
		r.mu.Unlock()
	}
}

// onBreak stops this device when its connection breaks again and again. A
// client that connects without end is a ban risk (TR8). The next start of the
// service tries it again.
func (r *relay) onBreak() {
	r.mu.Lock()
	defer r.mu.Unlock()
	recent := []time.Time{time.Now()}
	for _, at := range r.breaks {
		if time.Since(at) < time.Hour {
			recent = append(recent, at)
		}
	}
	if r.breaks = recent; len(recent) == maxBreaks+1 {
		r.state.failed("whatsapp_unstable")
		r.end("disconnected")
	}
}

// factsFor gives the timer and the admins of a group. It asks WhatsApp once
// for each connection, because both may change while we are away, and again
// for a group that it does not know.
func (r *relay) factsFor(group string) (*groupFacts, error) {
	r.groups.Lock()
	defer r.groups.Unlock()
	if f, ok := r.known[group]; ok {
		return f, nil
	}
	all, err := r.device.GetJoinedGroups(r.ctx)
	if err != nil {
		return nil, err
	}
	r.known = map[string]*groupFacts{}
	for _, g := range all {
		r.known[g.JID.String()] = factsOf(g)
	}
	if _, ok := r.known[group]; !ok {
		// Not on the list: no timer and no admin, until a new connection.
		r.known[group] = &groupFacts{admins: map[string]bool{}}
	}
	return r.known[group], nil
}

func (r *relay) setFacts(group string, f *groupFacts) {
	r.groups.Lock()
	defer r.groups.Unlock()
	if r.known != nil {
		r.known[group] = f
	}
}

// onGroupChange keeps the facts of a group true. A change of the admins makes
// the service ask WhatsApp again before the next message of the group.
func (r *relay) onGroupChange(e *events.GroupInfo) {
	r.groups.Lock()
	defer r.groups.Unlock()
	group := e.JID.String()
	f, ok := r.known[group]
	switch {
	case !ok:
	case len(e.Promote) > 0 || len(e.Demote) > 0 || len(e.Leave) > 0:
		delete(r.known, group)
	case e.Ephemeral != nil:
		f.timer = e.Ephemeral.IsEphemeral
	}
}

func (r *relay) forgetGroups() {
	r.groups.Lock()
	defer r.groups.Unlock()
	r.known = nil
}

func (r *relay) isStopped(group string) bool {
	r.groups.Lock()
	defer r.groups.Unlock()
	return r.stopped[group]
}

// stop reads a group no more. It answers false when the store did not keep
// that, so that the same message comes again.
func (r *relay) stop(group string) bool {
	r.groups.Lock()
	defer r.groups.Unlock()
	if !r.stopped[group] {
		r.stopped[group] = true
		r.state.stoppedGroups(len(r.stopped))
		r.state.failed("group_privacy_on")
	}
	if err := r.store.stopGroup(r.ctx, group); err != nil {
		r.state.failed("store")
		return false
	}
	return true
}
