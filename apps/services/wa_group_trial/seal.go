package main

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/hkdf"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"regexp"
	"strconv"
	"time"
)

// The wire, version 2: project-docs/specs/team_chats.md section 7.12.2, rules
// 4 to 8. contract/v2/vectors.json holds the numbers, and seal_test.go proves
// that this file makes them byte for byte.
const (
	sealInfo   = "metorite-wa-seal-v2"
	signInfo   = "metorite-wa-sign-v2"
	maxSkew    = 300     // seconds
	maxRequest = 1 << 20 // bytes of one body (rule 3)
	nonceSize  = 12
)

var (
	errSeal = errors.New("the envelope does not open")
	// orgShape is a lowercase UUID with dashes (rule 5). It is checked before
	// an org names a folder or a header.
	orgShape = regexp.MustCompile(`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`)
)

// keys are the two keys of version 2. HKDF-SHA256 takes them from the secret,
// with an empty salt.
type keys struct {
	seal cipher.AEAD
	sign []byte
	rand io.Reader // the nonce. A test gives a fixed one
}

func newKeys(secret string) (*keys, error) {
	sealKey, err := hkdf.Key(sha256.New, []byte(secret), nil, sealInfo, 32)
	if err != nil {
		return nil, err
	}
	signKey, err := hkdf.Key(sha256.New, []byte(secret), nil, signInfo, 32)
	if err != nil {
		return nil, err
	}
	block, err := aes.NewCipher(sealKey)
	if err != nil {
		return nil, err
	}
	aead, err := cipher.NewGCM(block)
	if err != nil {
		return nil, err
	}
	return &keys{seal: aead, sign: signKey, rand: rand.Reader}, nil
}

type envelope struct {
	V int    `json:"v"`
	N string `json:"n"`
	C string `json:"c"`
}

// requestText is the additional data of a request, and the start of its
// signature: "<time>.<path>.<org>".
func requestText(at int64, path, org string) string {
	return strconv.FormatInt(at, 10) + "." + path + "." + org
}

// answerText is the additional data of an answer, and the text of its
// signature: "answer.<status>.<signature of the request>".
func answerText(status int, request string) string {
	return "answer." + strconv.Itoa(status) + "." + request
}

// sealBody makes the envelope of one body.
func (k *keys) sealBody(plain []byte, aad string) ([]byte, error) {
	nonce := make([]byte, nonceSize)
	if _, err := io.ReadFull(k.rand, nonce); err != nil {
		return nil, err
	}
	sealed := k.seal.Seal(nil, nonce, plain, []byte(aad))
	return json.Marshal(envelope{
		V: 2, N: base64.StdEncoding.EncodeToString(nonce), C: base64.StdEncoding.EncodeToString(sealed),
	})
}

// openBody opens an envelope. Each failure is the same error, so no caller
// can tell a wrong key from a changed byte.
func (k *keys) openBody(raw []byte, aad string) ([]byte, error) {
	var env envelope
	if json.Unmarshal(raw, &env) != nil || env.V != 2 {
		return nil, errSeal
	}
	nonce, err := base64.StdEncoding.Strict().DecodeString(env.N)
	if err != nil || len(nonce) != nonceSize {
		return nil, errSeal
	}
	sealed, err := base64.StdEncoding.Strict().DecodeString(env.C)
	if err != nil {
		return nil, errSeal
	}
	plain, err := k.seal.Open(nil, nonce, sealed, []byte(aad))
	if err != nil {
		return nil, errSeal
	}
	return plain, nil
}

// signRequest is the HMAC over "<time>.<path>.<org>." and the raw envelope.
func (k *keys) signRequest(aad string, env []byte) string {
	mac := hmac.New(sha256.New, k.sign)
	mac.Write([]byte(aad + "."))
	mac.Write(env)
	return "sha256=" + hex.EncodeToString(mac.Sum(nil))
}

// signText is the HMAC over one text. An answer uses it.
func (k *keys) signText(text string) string {
	mac := hmac.New(sha256.New, k.sign)
	mac.Write([]byte(text))
	return "sha256=" + hex.EncodeToString(mac.Sum(nil))
}

func sameSignature(got, want string) bool {
	return hmac.Equal([]byte(got), []byte(want))
}

// checkRequest proves a request of the other side (rule 7), and gives its
// plain body. It checks the time, then the signature, then the seal.
func (k *keys) checkRequest(now time.Time, at, path, org, signature string, env []byte) ([]byte, error) {
	sec, err := strconv.ParseInt(at, 10, 64)
	if err != nil || strconv.FormatInt(sec, 10) != at {
		return nil, errSeal
	}
	if skew := now.Unix() - sec; skew > maxSkew || skew < -maxSkew {
		return nil, errSeal
	}
	if !orgShape.MatchString(org) {
		return nil, errSeal
	}
	aad := requestText(sec, path, org)
	if !sameSignature(signature, k.signRequest(aad, env)) {
		return nil, errSeal
	}
	return k.openBody(env, aad)
}
