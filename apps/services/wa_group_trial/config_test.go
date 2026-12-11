package main

import (
	"bytes"
	"context"
	"log"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// Not random, so that no scan takes it for a real secret.
var testSecret = strings.Repeat("example-", 4)

// goodEnv is an environment that the service accepts.
func goodEnv(t *testing.T) map[string]string {
	t.Helper()
	dir := t.TempDir()
	key := filepath.Join(dir, "key")
	if err := os.WriteFile(key, []byte(testKey+"\n"), 0o400); err != nil {
		t.Fatal(err)
	}
	return map[string]string{
		"WA_GROUP_TRIAL_GATEWAY":   "http://127.0.0.1:8080",
		"WA_GROUP_TRIAL_SECRET":    testSecret,
		"WA_GROUP_TRIAL_KEY_FILE":  key,
		"WA_GROUP_TRIAL_STATE_DIR": filepath.Join(dir, "state"),
	}
}

func TestAGoodEnvironmentLoads(t *testing.T) {
	env := goodEnv(t)
	for _, address := range []string{"http://127.0.0.1:8080", "http://localhost:8080/", "http://[::1]:8080"} {
		env["WA_GROUP_TRIAL_GATEWAY"] = address
		if _, err := loadConfig(func(n string) string { return env[n] }); err != nil {
			t.Errorf("%s: %v", address, err)
		}
	}
}

func TestAMissingOrUnsafeSettingRefusesTheStart(t *testing.T) {
	keyFile := func(text string, mode os.FileMode) func(*testing.T, map[string]string) {
		return func(t *testing.T, env map[string]string) {
			path := filepath.Join(t.TempDir(), "key")
			if err := os.WriteFile(path, []byte(text), 0o600); err != nil {
				t.Fatal(err)
			}
			if err := os.Chmod(path, mode); err != nil {
				t.Fatal(err)
			}
			env["WA_GROUP_TRIAL_KEY_FILE"] = path
		}
	}
	set := func(name, value string) func(*testing.T, map[string]string) {
		return func(_ *testing.T, env map[string]string) { env["WA_GROUP_TRIAL_"+name] = value }
	}
	for name, spoil := range map[string]func(*testing.T, map[string]string){
		"no secret":                 set("SECRET", ""),
		"a short secret":            set("SECRET", testSecret[1:]),
		"no gateway":                set("GATEWAY", ""),
		"a gateway outside":         set("GATEWAY", "http://api.example.com:8080"),
		"a gateway on the LAN":      set("GATEWAY", "http://10.0.0.5:8080"),
		"a gateway on 0.0.0.0":      set("GATEWAY", "http://0.0.0.0:8080"),
		"a loopback lookalike":      set("GATEWAY", "http://127.0.0.1.example.com:8080"),
		"a gateway with a user":     set("GATEWAY", "http://u:CANARY-password@127.0.0.1:8080"),
		"a gateway with a path":     set("GATEWAY", "http://127.0.0.1:8080/elsewhere"),
		"a gateway that is no http": set("GATEWAY", "unix:///run/docker.sock"),
		"no key file":               set("KEY_FILE", ""),
		"a lost key file":           set("KEY_FILE", "/nowhere/key"),
		"a folder as the key file":  set("KEY_FILE", "/"),
		"an empty key":              keyFile("", 0o600),
		"a short key":               keyFile(testKey[2:], 0o600),
		"a key that is not hex":     keyFile(strings.Repeat("zz", 64), 0o600),
		"a key with two like parts": keyFile(strings.Repeat("0f", 64), 0o600),
		"a key open to the world":   keyFile(testKey, 0o604),
		"a key the group may write": keyFile(testKey, 0o660),
		"a state folder that moves": set("STATE_DIR", "state"),
	} {
		t.Run(name, func(t *testing.T) {
			env := goodEnv(t)
			spoil(t, env)
			var out bytes.Buffer
			code := start(context.Background(), []string{"run"}, func(n string) string { return env[n] }, os.Stdout, log.New(&out, "", 0))
			if code != exitRefused || !strings.HasPrefix(out.String(), "refused to start: ") {
				t.Errorf("exit %d, log %q", code, out.String())
			}
			if strings.Contains(out.String(), "CANARY") || strings.Contains(out.String(), testKey[4:20]) ||
				strings.Contains(out.String(), testSecret[1:]) {
				t.Errorf("the log shows a value: %q", out.String())
			}
			if _, err := os.Stat(filepath.Join(env["WA_GROUP_TRIAL_STATE_DIR"], storeFile)); err == nil {
				t.Error("a refused start made a session store")
			}
		})
	}
}

// A systemd credential shows 0440, because systemd opens it with an ACL.
func TestAKeyThatTheGroupMayReadIsGood(t *testing.T) {
	path := filepath.Join(t.TempDir(), "key")
	if err := os.WriteFile(path, []byte(testKey), 0o440); err != nil {
		t.Fatal(err)
	}
	if got, err := readStoreKey(path); err != nil || got != testKey {
		t.Errorf("got %v", err)
	}
}

func TestRunNeedsAPairedDevice(t *testing.T) {
	env := goodEnv(t)
	getenv := func(n string) string { return env[n] }
	var out bytes.Buffer
	if code := start(context.Background(), []string{"run"}, getenv, os.Stdout, log.New(&out, "", 0)); code != exitRefused ||
		!strings.Contains(out.String(), "no device is paired") {
		t.Errorf("exit %d, log %q", code, out.String())
	}
	// Now the store exists. A start with another key refuses, and says why.
	out.Reset()
	if err := os.Chmod(env["WA_GROUP_TRIAL_KEY_FILE"], 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(env["WA_GROUP_TRIAL_KEY_FILE"], []byte(otherKey), 0o600); err != nil {
		t.Fatal(err)
	}
	if code := start(context.Background(), []string{"run"}, getenv, os.Stdout, log.New(&out, "", 0)); code != exitRefused ||
		!strings.Contains(out.String(), errStoreKey.Error()) {
		t.Errorf("exit %d, log %q", code, out.String())
	}
}

// A QR code and a group name go on a screen. A file or a pipe is not one.
func TestTheScreenCommandsNeedATerminal(t *testing.T) {
	pipe, err := os.CreateTemp(t.TempDir(), "screen")
	if err != nil {
		t.Fatal(err)
	}
	for _, args := range [][]string{{"pair"}, {"groups"}, {}, {"send"}, {"run", "now"}} {
		var out bytes.Buffer
		if code := start(context.Background(), args, func(string) string { return "" }, pipe, log.New(&out, "", 0)); code != exitRefused {
			t.Errorf("%v: exit %d", args, code)
		}
	}
}

func TestOneCopyRunsAtATime(t *testing.T) {
	dir := t.TempDir()
	first, err := lockFolder(dir)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := lockFolder(dir); err == nil {
		t.Error("a second copy started")
	}
	_ = first.Close()
	again, err := lockFolder(dir)
	if err != nil {
		t.Fatal(err)
	}
	_ = again.Close()
}

// Fix 7: one member can stop a group, so the owner can read it again.
func TestResumeReadsAStoppedGroupAgain(t *testing.T) {
	env := goodEnv(t)
	getenv := func(n string) string { return env[n] }
	dir := env["WA_GROUP_TRIAL_STATE_DIR"]
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	s := testStore(t, filepath.Join(dir, storeFile), testKey)
	for _, g := range []string{"120363000000000001@g.us", "120363000000000002@g.us"} {
		if err := s.stopGroup(context.Background(), g); err != nil {
			t.Fatal(err)
		}
	}
	_ = s.Close()
	pipe, err := os.CreateTemp(t.TempDir(), "screen")
	if err != nil {
		t.Fatal(err)
	}
	run := func(args ...string) (int, string) {
		var out bytes.Buffer
		return start(context.Background(), args, getenv, pipe, log.New(&out, "", 0)), out.String()
	}
	if code, out := run("resume", "120363000000000001@g.us"); code != exitDone || !strings.Contains(out, "read again") {
		t.Errorf("exit %d, log %q", code, out)
	}
	if code, out := run("resume", "120363000000000001@g.us"); code != exitDone || !strings.Contains(out, "not stopped") {
		t.Errorf("exit %d, log %q", code, out)
	}
	for _, bad := range [][]string{{"resume"}, {"resume", "'; DROP TABLE x"}, {"resume", "919800000002@s.whatsapp.net"}, {"resume", "1@g.us", "2@g.us"}} {
		if code, _ := run(bad...); code != exitRefused {
			t.Errorf("%v: exit %d", bad, code)
		}
	}
	got, err := testStore(t, filepath.Join(dir, storeFile), testKey).stoppedGroups(context.Background())
	if err != nil || len(got) != 1 || !got["120363000000000002@g.us"] {
		t.Errorf("stopped %v, %v", got, err)
	}
}
