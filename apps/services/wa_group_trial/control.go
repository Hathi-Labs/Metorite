package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"net/netip"
	"strconv"
	"time"

	"go.mau.fi/whatsmeow/types"
)

// The control address: the gateway calls it to pair, to read the status, to
// list the groups, to cancel, to log out, to post one answer and to send one direct
// message (rule 12). It listens on loopback
// only, it answers a loopback peer only, and each request is sealed and
// signed. The org comes from the signed header, and never from a body.
const (
	pathPair   = "/v2/pair"
	pathStatus = "/v2/status"
	pathGroups = "/v2/groups"
	pathCancel = "/v2/cancel"
	pathLogout = "/v2/logout"
	pathPeople = "/v2/people"

	groupsWait = 14 * time.Second // the control client waits 15 seconds
)

type control struct {
	keys  *keys
	fleet *fleet
	log   *log.Logger
	now   func() time.Time
}

func (c *control) ServeHTTP(w http.ResponseWriter, req *http.Request) {
	refuse := func(status int) {
		w.Header().Set("Cache-Control", "no-store")
		w.WriteHeader(status)
	}
	if !loopbackPeer(req.RemoteAddr) {
		refuse(http.StatusForbidden)
		return
	}
	switch req.URL.Path {
	case pathPair, pathStatus, pathGroups, pathCancel, pathLogout, pathPeople, pathAnswer, pathDirect, pathDirectMode:
	default:
		refuse(http.StatusNotFound)
		return
	}
	if req.Method != http.MethodPost {
		refuse(http.StatusMethodNotAllowed)
		return
	}
	env, err := io.ReadAll(io.LimitReader(req.Body, maxRequest+1))
	if err != nil || len(env) > maxRequest {
		refuse(http.StatusRequestEntityTooLarge)
		return
	}
	org := req.Header.Get("X-Metorite-Org")
	signature := req.Header.Get("X-Metorite-Signature")
	plain, err := c.keys.checkRequest(c.now(), req.Header.Get("X-Metorite-Time"), req.URL.Path, org, signature, env)
	var group types.JID
	var ask answerAsk
	var direct directAsk
	var on bool
	good := err == nil
	switch {
	case !good:
	case req.URL.Path == pathPeople:
		group, good = peopleOf(plain)
	case req.URL.Path == pathAnswer:
		ask, good = answerOf(plain)
	case req.URL.Path == pathDirect:
		direct, good = directAskOf(plain)
	case req.URL.Path == pathDirectMode:
		on, good = directModeOf(plain)
	default:
		good = emptyObject(plain)
	}
	if !good {
		// A 401 has no answer header (rule 7). The log has no value of it.
		c.log.Print("the control address refused a request")
		refuse(http.StatusUnauthorized)
		return
	}
	var status int
	var body any
	switch req.URL.Path {
	case pathPair:
		status, body = c.fleet.pair(org)
	case pathStatus:
		status, body = c.fleet.status(org)
	case pathGroups:
		ctx, cancel := context.WithTimeout(req.Context(), groupsWait)
		status, body = c.fleet.groups(ctx, org)
		cancel()
	case pathPeople:
		ctx, cancel := context.WithTimeout(req.Context(), groupsWait)
		status, body = c.fleet.people(ctx, org, group)
		cancel()
	case pathAnswer:
		ctx, cancel := context.WithTimeout(req.Context(), answerWait)
		status, body = c.fleet.answer(ctx, org, ask)
		cancel()
	case pathDirect:
		ctx, cancel := context.WithTimeout(req.Context(), answerWait)
		status, body = c.fleet.sendDirect(ctx, org, direct)
		cancel()
	case pathDirectMode:
		status, body = c.fleet.setDirectMode(req.Context(), org, on)
	case pathCancel:
		status, body = c.fleet.cancel(org)
	case pathLogout:
		status, body = c.fleet.logout(org)
	}
	c.answer(w, status, signature, body)
}

// answer seals and signs one answer. It fits one request and one status only
// (rule 8).
func (c *control) answer(w http.ResponseWriter, status int, request string, body any) {
	plain, err := json.Marshal(body)
	text := answerText(status, request)
	var env []byte
	if err == nil {
		env, err = c.keys.sealBody(plain, text)
	}
	w.Header().Set("Cache-Control", "no-store")
	if err != nil {
		w.WriteHeader(http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("X-Metorite-Answer", c.keys.signText(text))
	w.WriteHeader(status)
	_, _ = w.Write(env)
}

// emptyObject says whether a plain body is {} (control_request.schema.json).
func emptyObject(plain []byte) bool {
	var fields map[string]json.RawMessage
	return json.Unmarshal(plain, &fields) == nil && fields != nil && len(fields) == 0
}

func loopbackPeer(remote string) bool {
	at, err := netip.ParseAddrPort(remote)
	return err == nil && at.Addr().Unmap().IsLoopback()
}

var errNotLoopbackBind = errors.New("the control address must be loopback")

// listenControl opens the control address. It refuses a bind that is not
// loopback, also when the setting passed loadConfig.
func listenControl(address string) (net.Listener, error) {
	host, _, err := net.SplitHostPort(address)
	if ip := net.ParseIP(host); err != nil || ip == nil || !ip.IsLoopback() {
		return nil, errNotLoopbackBind
	}
	return net.Listen("tcp", address)
}

// serveControl answers until the context ends.
func serveControl(ctx context.Context, l net.Listener, c *control) error {
	server := &http.Server{
		Handler:           c,
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      groupsWait + 5*time.Second,
		MaxHeaderBytes:    16 << 10,
		ErrorLog:          log.New(io.Discard, "", 0),
	}
	done := make(chan struct{})
	go func() {
		defer close(done)
		<-ctx.Done()
		stop, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = server.Shutdown(stop)
	}()
	err := server.Serve(l)
	if errors.Is(err, http.ErrServerClosed) {
		<-done
		return nil
	}
	return err
}

// portOf is the port of an address, for the log.
func portOf(address string) string {
	_, port, _ := net.SplitHostPort(address)
	if _, err := strconv.Atoi(port); err != nil {
		return "?"
	}
	return port
}
