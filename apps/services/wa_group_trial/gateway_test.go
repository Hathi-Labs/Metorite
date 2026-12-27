package main

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"testing"
	"time"
)

func testGateway(t *testing.T, address string) *gateway {
	t.Helper()
	return newGateway(config{gateway: address, secret: testSecret}, testKeys(t))
}

// The bodies of the service are the plain texts of contract/v2/vectors.json,
// byte for byte.
func TestTheWireMatchesTheVectors(t *testing.T) {
	v := loadVectors(t)
	example := message{
		ID: "3EB0EXAMPLE1", Op: "new", SentAt: "2025-12-11T05:48:20Z", Kind: "text",
		SenderID: "100000000000001@lid", SenderName: "Example", Body: "hello",
	}
	tagging := example
	tagging.ID, tagging.MentionsMe = "3EB0EXAMPLE7", true
	for name, body := range map[string]any{
		"a message that mentions the device": batch{Device: testOwnID, GroupID: "120363000000000001@g.us", Messages: []message{tagging}},
		"a message, stored":                  batch{Device: testOwnID, GroupID: "120363000000000001@g.us", Messages: []message{example}},
		"a gap": batch{Device: testOwnID, Gap: &gap{
			Reason: "offline", From: "2025-12-11T05:00:00Z", To: "2025-12-11T05:30:00Z",
		}},
		"paired":    deviceEvent{Device: testOwnID, Event: "paired"},
		"connected": deviceEvent{Device: testOwnID, Event: "connected", Name: "Example Co"},
	} {
		raw, err := json.Marshal(body)
		if err != nil {
			t.Fatal(err)
		}
		if want := v.find(t, name).Plaintext; string(raw) != want {
			t.Errorf("%s:\n got %s\nwant %s", name, raw, want)
		}
	}
}

func TestEachAnswerOfTheGateway(t *testing.T) {
	k := testKeys(t)
	for status, want := range map[int]verdict{
		200: taken, 201: taken, 202: taken,
		404: notWanted,
		// A 204 has no body, so it cannot carry the sealed answer of rule 8.
		204: notTaken, 302: notTaken, 400: notTaken, 401: notTaken, 403: notTaken, 409: notTaken, 413: notTaken,
		422: notTaken, 429: notTaken, 500: notTaken, 502: notTaken, 503: notTaken,
	} {
		t.Run(strconv.Itoa(status), func(t *testing.T) {
			elsewhere := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) {
				t.Error("the service followed a redirect")
			}))
			defer elsewhere.Close()
			door := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
				raw, _ := io.ReadAll(req.Body)
				at := req.Header.Get("X-Metorite-Time")
				if req.Method != http.MethodPost || req.URL.Path != ingestPath {
					t.Errorf("%s %s", req.Method, req.URL.Path)
				}
				if sec, err := strconv.ParseInt(at, 10, 64); err != nil || time.Since(time.Unix(sec, 0)).Abs() > time.Minute {
					t.Errorf("the time %q", at)
				}
				signature := req.Header.Get("X-Metorite-Signature")
				plain, err := k.checkRequest(time.Now(), at, req.URL.Path, req.Header.Get("X-Metorite-Org"), signature, raw)
				if err != nil {
					t.Errorf("the request does not open: %v", err)
				}
				if strings.Contains(string(raw), "1@g.us") || strings.Contains(string(plain), testOrg) {
					t.Error("the envelope shows the body, or the body names the org")
				}
				text := answerText(status, signature)
				env, _ := k.sealBody([]byte("{}"), text)
				w.Header().Set("Location", elsewhere.URL)
				w.Header().Set("X-Metorite-Answer", k.signText(text))
				w.WriteHeader(status)
				_, _ = w.Write(env)
			}))
			defer door.Close()
			got, code := testGateway(t, door.URL).post(context.Background(), ingestPath, testOrg,
				batch{Device: testOwnID, GroupID: "1@g.us", Messages: []message{{ID: "A"}}})
			if got != want || (got == notTaken && status != 204) != (code == "gateway_"+strconv.Itoa(status)) {
				t.Errorf("verdict %d, code %q", got, code)
			}
		})
	}
}

func TestAGatewayThatDoesNotAnswer(t *testing.T) {
	door := httptest.NewServer(http.NotFoundHandler())
	door.Close()
	if got, code := testGateway(t, door.URL).post(context.Background(), ingestPath, testOrg, batch{}); got != notTaken || code != "gateway_no_answer" {
		t.Errorf("verdict %d, code %q", got, code)
	}
}

// loadConfig refuses such an address. This is the second lock, for a name
// that a changed hosts file sends elsewhere.
func TestTheServiceDialsLoopbackOnly(t *testing.T) {
	g := testGateway(t, "http://192.0.2.1:8080")
	_, err := g.http.Get("http://192.0.2.1:8080")
	if err == nil || !strings.Contains(err.Error(), errNotLoopback.Error()) {
		t.Errorf("got %v", err)
	}
	if g.http.Transport.(*http.Transport).Proxy != nil {
		t.Error("the service may use a proxy")
	}
}

// Only the gateway can let WhatsApp forget a message, and only with the
// answer of this request and this status (rule 8).
func TestAnUnsignedAnswerIsNotTaken(t *testing.T) {
	k := testKeys(t)
	other, err := newKeys("another-key-another-key-another-k")
	if err != nil {
		t.Fatal(err)
	}
	type answer func(status int, request string) (header string, env []byte)
	sealed := func(k *keys, text string) []byte { env, _ := k.sealBody([]byte("{}"), text); return env }
	for name, give := range map[string]answer{
		"no signature": func(s int, r string) (string, []byte) { return "", sealed(k, answerText(s, r)) },
		"another key": func(s int, r string) (string, []byte) {
			return other.signText(answerText(s, r)), sealed(other, answerText(s, r))
		},
		"another status": func(_ int, r string) (string, []byte) {
			return k.signText(answerText(500, r)), sealed(k, answerText(500, r))
		},
		"an old answer": func(s int, _ string) (string, []byte) {
			return k.signText(answerText(s, "sha256=00")), sealed(k, answerText(s, "sha256=00"))
		},
		"a request signature": func(s int, r string) (string, []byte) { return r, sealed(k, answerText(s, r)) },
		"a body of another answer": func(s int, r string) (string, []byte) {
			return k.signText(answerText(s, r)), sealed(k, answerText(s, "sha256=00"))
		},
		"a plain body": func(s int, r string) (string, []byte) { return k.signText(answerText(s, r)), []byte(`{"stored":[]}`) },
	} {
		for _, status := range []int{200, 404} {
			t.Run(name+" "+strconv.Itoa(status), func(t *testing.T) {
				door := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
					header, env := give(status, req.Header.Get("X-Metorite-Signature"))
					w.Header().Set("X-Metorite-Answer", header)
					w.WriteHeader(status)
					_, _ = w.Write(env)
				}))
				defer door.Close()
				got, code := testGateway(t, door.URL).post(context.Background(), ingestPath, testOrg,
					batch{Device: testOwnID, GroupID: "1@g.us", Messages: []message{{ID: "A"}}})
				if got != notTaken || code != "gateway_unsigned" {
					t.Errorf("verdict %d, code %q", got, code)
				}
			})
		}
	}
}
