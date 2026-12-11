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

// relay takes the events of the linked device. It gives each group message to
// the gateway, and it answers true only when the message needs no second try.
// whatsmeow acknowledges a message only after that answer.
type relay struct {
	ctx     context.Context
	device  linkedDevice
	gateway *gateway
	store   *sessionStore
	state   *state
	log     *log.Logger
	end     func(code int) // ends the process
	pause   func(try int) time.Duration

	mu       sync.Mutex
	held     []batch // deliveries that the gateway did not take, oldest first
	holding  bool
	tries    int
	calmFrom time.Time
	breaks   []time.Time
	// awayFrom is the start of the time away from WhatsApp, or zero. At the
	// start it is the last time that the state file was saved.
	awayFrom time.Time

	groups  sync.Mutex
	known   map[string]*groupFacts // nil means "ask WhatsApp"
	stopped map[string]bool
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
	defer func() {
		if recover() != nil {
			r.state.failed("handler_panic")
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
	case *events.Connected:
		r.forgetGroups()
		r.state.connected(true)
		r.log.Print("connected")
		r.onBack()
	case *events.Disconnected:
		r.state.connected(false)
		r.markAway()
		r.onBreak()
	case events.PermanentDisconnect:
		r.state.connected(false)
		r.state.failed(endCode(e))
		r.log.Print("WhatsApp ended the link: ", endCode(e))
		r.end(exitEnded)
	}
	return true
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
	return r.deliver(batch{GroupID: group, Messages: []message{msg}})
}

// groupsUnknown keeps the message for WhatsApp to send again. It counts as a
// break, so a list that never comes ends the process (TR8).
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

// took counts an answer of the gateway. A taken gap of a time away ends that
// time in the state file.
func (r *relay) took(b batch, answer verdict) {
	r.count(answer)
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
	answer, code := r.gateway.post(r.ctx, b)
	if answer == notTaken {
		r.state.notTaken(code)
		r.hold(&b)
		return
	}
	r.took(b, answer)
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
	answer, code := r.gateway.post(r.ctx, b)
	if answer == notTaken {
		r.state.notTaken(code)
		r.hold(&b)
		return false
	}
	r.took(b, answer)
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
// next connect (LIVE). So a message may reach the gateway twice.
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
	if time.Since(r.calmFrom) > calmAfter {
		r.tries = 0
	}
	go r.waitForGateway()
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
	r.log.Print("the gateway did not take a message, so the service left WhatsApp and waits")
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
	if err := r.device.Connect(); err != nil {
		r.state.failed("whatsapp_connect")
		r.end(exitFailed)
	}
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
		answer, code := r.gateway.post(r.ctx, next)
		if answer == notTaken {
			r.state.notTaken(code)
			r.state.save()
			return false
		}
		r.took(next, answer)
		r.mu.Lock()
		r.held = r.held[1:]
		r.mu.Unlock()
	}
}

// onBreak ends the process when the connection breaks again and again. A
// client that connects without end is a ban risk (TR8). systemd then waits.
func (r *relay) onBreak() {
	r.mu.Lock()
	defer r.mu.Unlock()
	recent := []time.Time{time.Now()}
	for _, at := range r.breaks {
		if time.Since(at) < time.Hour {
			recent = append(recent, at)
		}
	}
	if r.breaks = recent; len(recent) > maxBreaks {
		r.state.failed("whatsapp_unstable")
		r.end(exitFailed)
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
