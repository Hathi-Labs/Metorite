package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/netip"
	"strconv"
	"syscall"
	"time"
)

const (
	ingestPath = "/internal/team-chats/ingest"
	eventPath  = "/internal/team-chats/wa-event"
	voicePath  = "/internal/team-chats/voice"
	filePath   = "/internal/team-chats/file"

	maxVoiceRequest = 30 << 20 // bytes of one body of the voice path and the file path
	// The gateway decodes the note and waits for the speech service.
	voiceWait = 240 * time.Second
)

var errNotLoopback = errors.New("the address is not loopback")

// batch is the plain body of one ingest request. contract/v2/ingest.schema.json
// holds its fields. The org is in the signed header only (rule 9).
//
// A batch holds either messages or a gap, never both. A gap of a lost
// connection names no group, because it may hide a message of each group.
type batch struct {
	Device   string    `json:"device"`
	GroupID  string    `json:"group_id,omitempty"`
	Messages []message `json:"messages,omitempty"`
	Gap      *gap      `json:"gap,omitempty"`

	note *voiceNote // of the one message, and only for a voice note or a file
}

// stored is the plain answer to an ingest (contract/v2/stored.schema.json).
type stored struct {
	Stored []string `json:"stored"`
	Voice  []string `json:"voice"` // the notes whose audio the gateway wants
	Files  []string `json:"files"` // the media messages whose file it wants
}

// deviceEvent is the plain body of a wa-event request
// (contract/v2/event.schema.json).
type deviceEvent struct {
	Device string `json:"device"`
	Event  string `json:"event"`
	Name   string `json:"name,omitempty"`
}

// gap says that the record may miss messages (a hole). It is a claim of the
// service, and the gateway shows it as "may be missing".
type gap struct {
	Reason    string `json:"reason"`     // offline or undecryptable
	From      string `json:"from"`       // UTC
	To        string `json:"to"`         // UTC
	MessageID string `json:"message_id"` // the message that did not decrypt, or empty
}

type message struct {
	ID          string `json:"id"`
	Op          string `json:"op"`        // new, edit or delete
	TargetID    string `json:"target_id"` // the message that an edit or a delete changes
	ByAdmin     bool   `json:"by_admin"`  // a delete by a group admin
	SentAt      string `json:"sent_at"`
	Kind        string `json:"kind"` // text, media, voice or system
	SenderID    string `json:"sender_id"`
	SenderPhone string `json:"sender_phone"`
	SenderName  string `json:"sender_name"`
	Body        string `json:"body"`
	MediaName   string `json:"media_name"`
	ReplyToID   string `json:"reply_to_id"`
	// MentionsMe is true when a new message mentions this device (tag.go). It
	// is on the wire only when it is true.
	MentionsMe bool `json:"mentions_me,omitempty"`
}

type verdict int

const (
	notTaken  verdict = iota // keep it, and do not acknowledge it
	taken                    // the gateway has it
	notWanted                // the door is off for this org
)

type gateway struct {
	base string
	keys *keys
	http *http.Client
	slow *http.Client // for the voice path and the file path only
	now  func() time.Time
	// voice holds one entry for each note or file that runs, over all devices.
	voice chan struct{}
	large chan struct{} // one entry while a large note runs
}

func newGateway(c config, k *keys) *gateway {
	dialer := &net.Dialer{
		Timeout: 5 * time.Second,
		// "localhost" is only a name. This reads the address that it dials.
		Control: func(_, address string, _ syscall.RawConn) error {
			if to, err := netip.ParseAddrPort(address); err != nil || !to.Addr().Unmap().IsLoopback() {
				return errNotLoopback
			}
			return nil
		},
	}
	client := func(wait time.Duration) *http.Client {
		return &http.Client{
			Timeout:       wait,
			Transport:     &http.Transport{Proxy: nil, DialContext: dialer.DialContext, DisableKeepAlives: true},
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		}
	}
	return &gateway{
		base:  c.gateway,
		keys:  k,
		now:   time.Now,
		http:  client(10 * time.Second), // the handler queue of whatsmeow waits for this answer
		slow:  client(voiceWait),
		voice: make(chan struct{}, voiceSlots),
		large: make(chan struct{}, 1),
	}
}

// post sends one body for one org. The second answer is a short code for the
// state file. It never holds a text from the gateway.
func (g *gateway) post(ctx context.Context, path, org string, body any) (verdict, string) {
	answer, _, code := g.send(ctx, g.http, maxRequest, path, org, body)
	return answer, code
}

// ingest sends one batch, and reads what the gateway stored and asks for. An
// answer that does not parse asks for nothing. The batch is still taken.
func (g *gateway) ingest(ctx context.Context, org string, b batch) (verdict, stored, string) {
	var said stored
	answer, plain, code := g.send(ctx, g.http, maxRequest, ingestPath, org, b)
	if code == "gateway_422" && b.tagged() {
		// A gateway from before the tag refuses the field, as after a rollback.
		// The message matters more than its tag, so it goes again without it.
		answer, plain, code = g.send(ctx, g.http, maxRequest, ingestPath, org, b.untagged())
	}
	if answer == taken && json.Unmarshal(plain, &said) != nil {
		said = stored{}
	}
	return answer, said, code
}

// sendMedia sends one voice note or one file.
func (g *gateway) sendMedia(ctx context.Context, org, path string, b any) (verdict, string) {
	answer, _, code := g.send(ctx, g.slow, maxVoiceRequest, path, org, b)
	return answer, code
}

// send seals, signs and sends one body, and gives the plain answer.
func (g *gateway) send(ctx context.Context, client *http.Client, limit int, path, org string, body any,
) (verdict, []byte, string) {
	plain, err := json.Marshal(body)
	if err != nil || len(plain) > limit {
		return notTaken, nil, "batch_unreadable"
	}
	at := g.now().Unix()
	aad := requestText(at, path, org)
	env, err := g.keys.sealBody(plain, aad)
	if err != nil {
		return notTaken, nil, "seal_failed"
	}
	signature := g.keys.signRequest(aad, env)
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, g.base+path, bytes.NewReader(env))
	if err != nil {
		return notTaken, nil, "gateway_no_answer"
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Metorite-Time", strconv.FormatInt(at, 10))
	req.Header.Set("X-Metorite-Org", org)
	req.Header.Set("X-Metorite-Signature", signature)
	res, err := client.Do(req)
	if err != nil {
		return notTaken, nil, "gateway_no_answer"
	}
	defer res.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(res.Body, maxRequest))
	if err != nil {
		return notTaken, nil, "gateway_no_answer"
	}
	var answer verdict
	switch {
	case res.StatusCode >= 200 && res.StatusCode < 300:
		answer = taken
	case res.StatusCode == http.StatusNotFound:
		answer = notWanted
	default:
		// A 503 of the flood cap or of a database fault lands here too: the
		// line of this device waits (rule 11).
		return notTaken, nil, "gateway_" + strconv.Itoa(res.StatusCode)
	}
	// Each of these two answers lets WhatsApp forget the message. So only the
	// gateway may give one: another process on the port cannot sign it, and
	// an answer of another request or status does not fit (rule 8).
	text := answerText(res.StatusCode, signature)
	if !sameSignature(res.Header.Get("X-Metorite-Answer"), g.keys.signText(text)) {
		return notTaken, nil, "gateway_unsigned"
	}
	opened, err := g.keys.openBody(raw, text)
	if err != nil {
		return notTaken, nil, "gateway_unsigned"
	}
	return answer, opened, ""
}
