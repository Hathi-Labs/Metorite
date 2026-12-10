package main

import (
	"bytes"
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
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

const ingestPath = "/internal/team-chats/ingest"

var errNotLoopback = errors.New("the address is not loopback")

// batch is the body of one request. README.md and contract/ hold the contract.
// It names no organization: the gateway knows which one (TR1).
type batch struct {
	GroupID  string    `json:"group_id"`
	Messages []message `json:"messages"`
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
}

type verdict int

const (
	notTaken  verdict = iota // keep it, and do not acknowledge it
	taken                    // the gateway has it
	notWanted                // the door is off, or no admin linked the group
)

type gateway struct {
	url    string
	secret string
	http   *http.Client
}

func newGateway(c config) *gateway {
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
	return &gateway{
		url:    c.gateway + ingestPath,
		secret: c.secret,
		http: &http.Client{
			// The handler queue of whatsmeow waits for this answer.
			Timeout:       10 * time.Second,
			Transport:     &http.Transport{Proxy: nil, DialContext: dialer.DialContext, DisableKeepAlives: true},
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
	}
}

// post gives a batch to the gateway. The second answer is a short code for the
// state file. It never holds a text from the gateway.
func (g *gateway) post(ctx context.Context, b batch) (verdict, string) {
	body, err := json.Marshal(b)
	if err != nil {
		return notTaken, "batch_unreadable"
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, g.url, bytes.NewReader(body))
	if err != nil {
		return notTaken, "gateway_no_answer"
	}
	at := strconv.FormatInt(time.Now().Unix(), 10)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Metorite-Time", at)
	req.Header.Set("X-Metorite-Signature", sign(g.secret, at, body))
	res, err := g.http.Do(req)
	if err != nil {
		return notTaken, "gateway_no_answer"
	}
	defer res.Body.Close()
	_, _ = io.Copy(io.Discard, io.LimitReader(res.Body, 64<<10))
	switch {
	case res.StatusCode >= 200 && res.StatusCode < 300:
		return taken, ""
	case res.StatusCode == http.StatusNotFound:
		return notWanted, ""
	}
	return notTaken, "gateway_" + strconv.Itoa(res.StatusCode)
}

// sign is HMAC-SHA256 over the time, a dot and the exact bytes of the body.
func sign(secret, at string, body []byte) string {
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write([]byte(at + "."))
	mac.Write(body)
	return "sha256=" + hex.EncodeToString(mac.Sum(nil))
}
