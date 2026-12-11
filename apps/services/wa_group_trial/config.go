package main

import (
	"cmp"
	"encoding/hex"
	"errors"
	"net/url"
	"os"
	"path/filepath"
	"strings"
)

const (
	defaultStateDir = "/var/lib/acb-wa-group-trial"
	minSecretChars  = 32
	storeKeyBytes   = 64 // AES-256 in XTS mode takes two keys of 32 bytes
)

// config is all that the service reads from its environment. Each name starts
// with WA_GROUP_TRIAL_. A missing or unsafe value refuses the start (TR3).
type config struct {
	gateway  string // always loopback
	secret   string // signs each request to the gateway
	storeKey string // hex
	stateDir string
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

// readStoreKey reads the key of the session store. A systemd credential gives
// the file (LoadCredential).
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
