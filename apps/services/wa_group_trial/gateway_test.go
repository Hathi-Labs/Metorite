package main

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"reflect"
	"strconv"
	"strings"
	"testing"
	"time"
)

func testGateway(address string) *gateway {
	return newGateway(config{gateway: address, secret: testSecret})
}

// contract/example.json is what FO-71a reads to build the other side.
func TestTheWireMatchesTheContract(t *testing.T) {
	ours := batch{GroupID: "120363000000000001@g.us", Messages: []message{
		{
			ID: "3EB0A1B2C3D4E5F60001", Op: "new", SentAt: "2026-12-10T13:00:00Z", Kind: "media",
			SenderID: "777000111222333@lid", SenderPhone: "919800000002", SenderName: "Asha",
			Body: "The invoice for the second order", MediaName: "invoice.pdf", ReplyToID: "3EB0A1B2C3D4E5F60000",
		},
		{
			ID: "3EB0A1B2C3D4E5F60002", Op: "edit", TargetID: "3EB0A1B2C3D4E5F60001", SentAt: "2026-12-10T13:02:00Z",
			Kind: "media", SenderID: "777000111222333@lid", SenderName: "Asha", Body: "The invoice for the third order",
		},
		{
			ID: "3EB0A1B2C3D4E5F60003", Op: "delete", TargetID: "3EB0A1B2C3D4E5F60001", ByAdmin: true,
			SentAt: "2026-12-10T13:05:00Z", Kind: "system", SenderID: "919800000003@s.whatsapp.net",
			SenderPhone: "919800000003", SenderName: "Ravi",
		},
	}}
	raw, err := json.Marshal(ours)
	if err != nil {
		t.Fatal(err)
	}
	example, err := os.ReadFile("contract/example.json")
	if err != nil {
		t.Fatal(err)
	}
	var got, want any
	if json.Unmarshal(raw, &got) != nil || json.Unmarshal(example, &want) != nil || !reflect.DeepEqual(got, want) {
		t.Errorf("the wire and contract/example.json differ:\n%s", raw)
	}
}

// The same numbers stand in README.md, for the other side.
func TestTheSignatureOfTheContract(t *testing.T) {
	got := sign(testSecret, "1765432100", []byte(`{"group_id":"120363000000000001@g.us","messages":[]}`))
	const want = "sha256=866290b8ac49a9acf97bba5b2e58fc7dfc2180d0536146bcc1982b6e5e30b793"
	if got != want {
		t.Errorf("got %s", got)
	}
	readme, err := os.ReadFile("README.md")
	if err != nil || !strings.Contains(string(readme), want) {
		t.Error("README.md does not hold this signature")
	}
}

func TestEachAnswerOfTheGateway(t *testing.T) {
	for status, want := range map[int]verdict{
		200: taken, 201: taken, 202: taken, 204: taken,
		404: notWanted,
		302: notTaken, 400: notTaken, 401: notTaken, 403: notTaken, 409: notTaken, 413: notTaken,
		422: notTaken, 429: notTaken, 500: notTaken, 502: notTaken, 503: notTaken,
	} {
		t.Run(strconv.Itoa(status), func(t *testing.T) {
			elsewhere := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) {
				t.Error("the service followed a redirect")
			}))
			defer elsewhere.Close()
			door := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
				body, _ := io.ReadAll(req.Body)
				at := req.Header.Get("X-Metorite-Time")
				if req.Method != http.MethodPost || req.URL.Path != "/internal/team-chats/ingest" {
					t.Errorf("%s %s", req.Method, req.URL.Path)
				}
				if sec, err := strconv.ParseInt(at, 10, 64); err != nil || time.Since(time.Unix(sec, 0)).Abs() > time.Minute {
					t.Errorf("the time %q", at)
				}
				if req.Header.Get("X-Metorite-Signature") != sign(testSecret, at, body) {
					t.Error("the signature does not match the raw body")
				}
				if strings.Contains(string(body), "organization") {
					t.Error("the body names an organization")
				}
				w.Header().Set("Location", elsewhere.URL)
				w.Header().Set("X-Metorite-Answer", signAnswer(testSecret, status, req.Header.Get("X-Metorite-Signature")))
				w.WriteHeader(status)
				_, _ = io.WriteString(w, "CANARY-from-the-gateway")
			}))
			defer door.Close()
			got, code := testGateway(door.URL).post(context.Background(), batch{GroupID: "1@g.us", Messages: []message{{ID: "A"}}})
			if got != want || strings.Contains(code, "CANARY") || (got == notTaken) != (code == "gateway_"+strconv.Itoa(status)) {
				t.Errorf("verdict %d, code %q", got, code)
			}
		})
	}
}

func TestAGatewayThatDoesNotAnswer(t *testing.T) {
	door := httptest.NewServer(http.NotFoundHandler())
	door.Close()
	if got, code := testGateway(door.URL).post(context.Background(), batch{}); got != notTaken || code != "gateway_no_answer" {
		t.Errorf("verdict %d, code %q", got, code)
	}
}

// loadConfig refuses such an address. This is the second lock, for a name
// that a changed hosts file sends elsewhere.
func TestTheServiceDialsLoopbackOnly(t *testing.T) {
	g := testGateway("http://192.0.2.1:8080")
	_, err := g.http.Get("http://192.0.2.1:8080")
	if err == nil || !strings.Contains(err.Error(), errNotLoopback.Error()) {
		t.Errorf("got %v", err)
	}
	if g.http.Transport.(*http.Transport).Proxy != nil {
		t.Error("the service may use a proxy")
	}
}

// Fix 5: only the gateway can let WhatsApp forget a message.
func TestAnUnsignedAnswerIsNotTaken(t *testing.T) {
	for name, answer := range map[string]func(status int, request string) string{
		"no signature":        func(int, string) string { return "" },
		"another key":         func(s int, r string) string { return signAnswer("another-key-another-key-another-k", s, r) },
		"another status":      func(_ int, r string) string { return signAnswer(testSecret, 500, r) },
		"an old answer":       func(s int, _ string) string { return signAnswer(testSecret, s, "sha256=00") },
		"a request signature": func(_ int, r string) string { return r },
	} {
		for _, status := range []int{200, 404} {
			t.Run(name+" "+strconv.Itoa(status), func(t *testing.T) {
				door := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
					w.Header().Set("X-Metorite-Answer", answer(status, req.Header.Get("X-Metorite-Signature")))
					w.WriteHeader(status)
				}))
				defer door.Close()
				got, code := testGateway(door.URL).post(context.Background(), batch{GroupID: "1@g.us", Messages: []message{{ID: "A"}}})
				if got != notTaken || code != "gateway_unsigned" {
					t.Errorf("verdict %d, code %q", got, code)
				}
			})
		}
	}
}

// contract/gap.example.json is the other body that FO-71a reads.
func TestTheGapMatchesTheContract(t *testing.T) {
	ours := []batch{
		{Gap: &gap{Reason: "offline", From: "2026-12-10T13:00:00Z", To: "2026-12-10T14:30:00Z"}},
		{GroupID: "120363000000000001@g.us", Gap: &gap{
			Reason: "undecryptable", From: "2026-12-10T13:10:00Z", To: "2026-12-10T13:10:00Z", MessageID: "3EB0A1B2C3D4E5F60009",
		}},
	}
	raw, err := json.Marshal(ours)
	if err != nil {
		t.Fatal(err)
	}
	example, err := os.ReadFile("contract/gap.example.json")
	if err != nil {
		t.Fatal(err)
	}
	var got, want any
	if json.Unmarshal(raw, &got) != nil || json.Unmarshal(example, &want) != nil || !reflect.DeepEqual(got, want) {
		t.Errorf("the wire and contract/gap.example.json differ:\n%s", raw)
	}
}
