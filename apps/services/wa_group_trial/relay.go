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

	groups  sync.Mutex
	timers  map[string]bool // nil means "ask WhatsApp"
	stopped map[string]bool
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
	case *events.GroupInfo:
		if e.Ephemeral != nil {
			r.setTimer(e.JID.String(), e.Ephemeral.IsEphemeral)
		}
	case *events.JoinedGroup:
		r.setTimer(e.JID.String(), e.IsEphemeral)
	case *events.Connected:
		r.forgetTimers()
		r.state.connected(true)
		r.log.Print("connected")
	case *events.Disconnected:
		r.state.connected(false)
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
	if reason == keep && r.isStopped(group) {
		reason = dropPrivacy
	}
	if reason == keep {
		timer, err := r.hasTimer(group)
		if err != nil {
			r.state.notTaken("groups_unknown")
			r.hold(nil)
			return false
		}
		if timer {
			reason = dropDisappearing
		}
	}
	if reason != keep {
		r.state.dropped(reason)
		return true
	}
	return r.deliver(batch{GroupID: group, Messages: []message{msg}})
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
	r.count(answer)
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
		r.count(answer)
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

// hasTimer says whether a group has disappearing messages. It asks WhatsApp
// once for each connection, because a timer may change while we are away.
func (r *relay) hasTimer(group string) (bool, error) {
	r.groups.Lock()
	defer r.groups.Unlock()
	if r.timers == nil {
		all, err := r.device.GetJoinedGroups(r.ctx)
		if err != nil {
			return false, err
		}
		r.timers = timersOf(all)
	}
	return r.timers[group], nil
}

func timersOf(all []*types.GroupInfo) map[string]bool {
	out := map[string]bool{}
	for _, g := range all {
		out[g.JID.String()] = g.IsEphemeral
	}
	return out
}

func (r *relay) setTimer(group string, on bool) {
	r.groups.Lock()
	defer r.groups.Unlock()
	if r.timers != nil {
		r.timers[group] = on
	}
}

func (r *relay) forgetTimers() {
	r.groups.Lock()
	defer r.groups.Unlock()
	r.timers = nil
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
