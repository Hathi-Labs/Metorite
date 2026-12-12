package main

import (
	"bytes"
	"crypto/hkdf"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"os"
	"strconv"
	"testing"
	"time"
)

// vectors is contract/v2/vectors.json. The gateway (TC-WA-1) tests against
// the same file, so the two sides agree byte for byte.
type vectors struct {
	Secret     string       `json:"secret"`
	SealKeyHex string       `json:"seal_key_hex"`
	SignKeyHex string       `json:"sign_key_hex"`
	Cases      []vectorCase `json:"cases"`
	Refused    []vectorCase `json:"refused"`
}

type vectorCase struct {
	Name            string `json:"name"`
	Path            string `json:"path"`
	Org             string `json:"org"`
	Time            int64  `json:"time"`
	Plaintext       string `json:"plaintext"`
	Envelope        string `json:"envelope"`
	Signature       string `json:"signature"`
	AnswerStatus    int    `json:"answer_status"`
	AnswerSignature string `json:"answer_signature"`
	AnswerPlaintext string `json:"answer_plaintext"`
	AnswerEnvelope  string `json:"answer_envelope"`
}

func loadVectors(t *testing.T) vectors {
	t.Helper()
	raw, err := os.ReadFile("contract/v2/vectors.json")
	if err != nil {
		t.Fatal(err)
	}
	var v vectors
	if err := json.Unmarshal(raw, &v); err != nil {
		t.Fatal(err)
	}
	if len(v.Cases) < 10 || len(v.Refused) == 0 {
		t.Fatalf("the vectors hold %d cases", len(v.Cases))
	}
	return v
}

func (v vectors) find(t *testing.T, name string) vectorCase {
	t.Helper()
	for _, c := range v.Cases {
		if c.Name == name {
			return c
		}
	}
	t.Fatalf("no vector %q", name)
	return vectorCase{}
}

// nonceOf gives a reader that yields the nonce of an envelope, so a seal makes
// the same bytes as the vector.
func nonceOf(t *testing.T, env string) *bytes.Reader {
	t.Helper()
	var e envelope
	if err := json.Unmarshal([]byte(env), &e); err != nil {
		t.Fatal(err)
	}
	n, err := base64.StdEncoding.DecodeString(e.N)
	if err != nil {
		t.Fatal(err)
	}
	return bytes.NewReader(n)
}

func TestTheKeysComeFromTheSecret(t *testing.T) {
	v := loadVectors(t)
	if v.Secret != testSecret {
		t.Fatal("the test secret is not the secret of the vectors")
	}
	seal, _ := hkdf.Key(sha256.New, []byte(v.Secret), nil, sealInfo, 32)
	if hex.EncodeToString(seal) != v.SealKeyHex {
		t.Error("the seal key differs")
	}
	if hex.EncodeToString(testKeys(t).sign) != v.SignKeyHex {
		t.Error("the sign key differs")
	}
}

// Each case: the seal, the signature, the open, the answer and its signature.
func TestEachVectorSealsSignsAndAnswers(t *testing.T) {
	v := loadVectors(t)
	k := testKeys(t)
	for _, c := range v.Cases {
		t.Run(c.Name, func(t *testing.T) {
			aad := requestText(c.Time, c.Path, c.Org)
			k.rand = nonceOf(t, c.Envelope)
			env, err := k.sealBody([]byte(c.Plaintext), aad)
			if err != nil || string(env) != c.Envelope {
				t.Errorf("the envelope differs (%v):\n got %s\nwant %s", err, env, c.Envelope)
			}
			if got := k.signRequest(aad, []byte(c.Envelope)); got != c.Signature {
				t.Errorf("the signature differs: %s", got)
			}
			at := time.Unix(c.Time, 0)
			plain, err := k.checkRequest(at, timeText(c.Time), c.Path, c.Org, c.Signature, []byte(c.Envelope))
			if err != nil || string(plain) != c.Plaintext {
				t.Errorf("the request does not open: %v", err)
			}
			text := answerText(c.AnswerStatus, c.Signature)
			if got := k.signText(text); got != c.AnswerSignature {
				t.Errorf("the answer signature differs: %s", got)
			}
			k.rand = nonceOf(t, c.AnswerEnvelope)
			answer, err := k.sealBody([]byte(c.AnswerPlaintext), text)
			if err != nil || string(answer) != c.AnswerEnvelope {
				t.Errorf("the answer envelope differs: %s", answer)
			}
			opened, err := k.openBody([]byte(c.AnswerEnvelope), text)
			if err != nil || string(opened) != c.AnswerPlaintext {
				t.Errorf("the answer does not open: %v", err)
			}
		})
	}
}

func timeText(at int64) string { return strconv.FormatInt(at, 10) }

// The refused case of the vectors, a changed org, a changed byte, a changed
// path and a time out of the window: each one gets the same refusal.
func TestAChangedRequestIsRefused(t *testing.T) {
	v := loadVectors(t)
	k := testKeys(t)
	for _, c := range v.Refused {
		if _, err := k.checkRequest(time.Unix(c.Time, 0), timeText(c.Time), c.Path, c.Org, c.Signature, []byte(c.Envelope)); err == nil {
			t.Errorf("%s: it opened", c.Name)
		}
	}
	c := v.Cases[0]
	at := time.Unix(c.Time, 0)
	flipped := []byte(c.Envelope)
	flipped[len(flipped)-5] ^= 1
	for name, try := range map[string]func() error{
		"another org": func() error {
			_, err := k.checkRequest(at, timeText(c.Time), c.Path, otherOrg, c.Signature, []byte(c.Envelope))
			return err
		},
		"a changed byte": func() error {
			_, err := k.checkRequest(at, timeText(c.Time), c.Path, c.Org, c.Signature, flipped)
			return err
		},
		"another path": func() error {
			_, err := k.checkRequest(at, timeText(c.Time), eventPath, c.Org, c.Signature, []byte(c.Envelope))
			return err
		},
		"301 seconds late": func() error {
			_, err := k.checkRequest(at.Add(301*time.Second), timeText(c.Time), c.Path, c.Org, c.Signature, []byte(c.Envelope))
			return err
		},
		"301 seconds early": func() error {
			_, err := k.checkRequest(at.Add(-301*time.Second), timeText(c.Time), c.Path, c.Org, c.Signature, []byte(c.Envelope))
			return err
		},
		"a time with a sign": func() error {
			_, err := k.checkRequest(at, "+"+timeText(c.Time), c.Path, c.Org, c.Signature, []byte(c.Envelope))
			return err
		},
		"an org in capitals": func() error {
			_, err := k.checkRequest(at, timeText(c.Time), c.Path, "00000000-0000-4000-8000-000000000AAA", c.Signature, []byte(c.Envelope))
			return err
		},
		"a signature of another key": func() error {
			other, _ := newKeys("another-key-another-key-another-k")
			sig := other.signRequest(requestText(c.Time, c.Path, c.Org), []byte(c.Envelope))
			_, err := k.checkRequest(at, timeText(c.Time), c.Path, c.Org, sig, []byte(c.Envelope))
			return err
		},
	} {
		if try() == nil {
			t.Errorf("%s: it opened", name)
		}
	}
	// 300 seconds is still in the window.
	if _, err := k.checkRequest(at.Add(300*time.Second), timeText(c.Time), c.Path, c.Org, c.Signature, []byte(c.Envelope)); err != nil {
		t.Errorf("300 seconds: %v", err)
	}
}

// The answer of one request does not open as the answer of another one.
func TestAnAnswerFitsOneRequestOnly(t *testing.T) {
	v := loadVectors(t)
	k := testKeys(t)
	a, b := v.Cases[0], v.Cases[1]
	if _, err := k.openBody([]byte(a.AnswerEnvelope), answerText(b.AnswerStatus, b.Signature)); err == nil {
		t.Error("an answer opened for another request")
	}
	if _, err := k.openBody([]byte(a.AnswerEnvelope), answerText(404, a.Signature)); err == nil {
		t.Error("an answer opened for another status")
	}
}
