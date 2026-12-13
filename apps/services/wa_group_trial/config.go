package main

import (
	"cmp"
	"encoding/hex"
	"errors"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

const (
	defaultStateDir   = "/var/lib/acb-wa-group-trial"
	defaultControl    = "127.0.0.1:8096"
	defaultMaxDevices = 20
	minSecretChars    = 32
	storeKeyBytes     = 64 // AES-256 in XTS mode takes two keys of 32 bytes
)

// config is all that the service reads from its environment. Each name starts
// with WA_GROUP_TRIAL_. A missing or unsafe value refuses the start (TR3).
type config struct {
	gateway    string // always loopback
	secret     string // the two keys of the wire come from it
	storeKey   string // hex
	stateDir   string
	control    string // host:port of the control address, always loopback
	maxDevices int
}

// No error here shows a value: an address may hold a password.
func loadConfig(getenv func(string) string) (config, error) {
	var c config
	var err error
	if c.gateway, err = loopbackURL(getenv("WA_GROUP_TRIAL_GATEWAY")); err != nil {
		return config{}, err
	}
	if c.secret = getenv("WA_GROUP_TRIAL_SECRET"); len(c.secret) < minSecretChars {
		return config{}, errors.New("WA_GROUP_TRIAL_SECRET is missing or shorter than 32 characters")
	}
	if c.storeKey, err = readStoreKey(getenv("WA_GROUP_TRIAL_KEY_FILE")); err != nil {
		return config{}, err
	}
	c.stateDir = cmp.Or(getenv("WA_GROUP_TRIAL_STATE_DIR"), defaultStateDir)
	if !filepath.IsAbs(c.stateDir) {
		return config{}, errors.New("WA_GROUP_TRIAL_STATE_DIR must be a full path")
	}
	if c.control, err = loopbackBind(cmp.Or(getenv("WA_GROUP_TRIAL_CONTROL"), defaultControl)); err != nil {
		return config{}, err
	}
	c.maxDevices = defaultMaxDevices
	if raw := getenv("WA_GROUP_TRIAL_MAX_DEVICES"); raw != "" {
		n, err := strconv.Atoi(raw)
		if err != nil || n < 1 || n > 200 {
			return config{}, errors.New("WA_GROUP_TRIAL_MAX_DEVICES must be a number from 1 to 200")
		}
		c.maxDevices = n
	}
	return c, nil
}

func loopbackURL(raw string) (string, error) {
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "http" || u.User != nil || u.RawQuery != "" || strings.Trim(u.Path, "/") != "" {
		return "", errors.New("WA_GROUP_TRIAL_GATEWAY must be an http address with no path")
	}
	switch u.Hostname() {
	case "127.0.0.1", "::1", "localhost":
		return "http://" + u.Host, nil
	}
	return "", errors.New("WA_GROUP_TRIAL_GATEWAY must be on 127.0.0.1, ::1 or localhost")
}

// loopbackBind takes "127.0.0.1:8096" or "http://127.0.0.1:8096". Only a
// loopback address starts, so no other machine reaches the control address.
func loopbackBind(raw string) (string, error) {
	refused := errors.New("WA_GROUP_TRIAL_CONTROL must be 127.0.0.1:<port> or [::1]:<port>")
	if strings.HasPrefix(raw, "http://") {
		u, err := url.Parse(raw)
		if err != nil || u.User != nil || u.RawQuery != "" || strings.Trim(u.Path, "/") != "" {
			return "", refused
		}
		raw = u.Host
	}
	host, port, err := net.SplitHostPort(raw)
	if err != nil {
		return "", refused
	}
	if n, err := strconv.Atoi(port); err != nil || n < 1 || n > 65535 {
		return "", refused
	}
	if ip := net.ParseIP(host); ip == nil || !ip.IsLoopback() {
		return "", refused
	}
	return net.JoinHostPort(host, port), nil
}

// readStoreKey reads the key of the session stores. A systemd credential
// gives the file (LoadCredential).
func readStoreKey(path string) (string, error) {
	info, err := os.Stat(path)
	if err != nil || !info.Mode().IsRegular() {
		return "", errors.New("WA_GROUP_TRIAL_KEY_FILE names no file")
	}
	// The group may read it. systemd opens a credential to the user of the unit
	// with an ACL, and its mode then shows 0440.
	if info.Mode().Perm()&0o027 != 0 {
		return "", errors.New("the key file is open to other users")
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return "", errors.New("the key file does not open")
	}
	key := strings.ToLower(strings.TrimSpace(string(raw)))
	bytes, err := hex.DecodeString(key)
	if err != nil || len(bytes) != storeKeyBytes || string(bytes[:32]) == string(bytes[32:]) {
		return "", errors.New("the key file must hold 128 hex characters: openssl rand -hex 64")
	}
	return key, nil
}
