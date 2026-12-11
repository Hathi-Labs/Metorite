package main

import (
	"encoding/json"
	"os"
	"sync"
	"time"
)

const stateFile = "state.json"

// state is what a person may read about the service. It holds no text, no name
// and no phone. An older group id starts with the phone of the person who made
// the group, so it holds no group id either.
type state struct {
	mu   sync.Mutex
	path string
	now  stateFields
}

type stateFields struct {
	Connected       bool         `json:"connected"`
	LastConnectedAt string       `json:"last_connected_at"`
	LastError       string       `json:"last_error"` // a short code
	StartedAt       string       `json:"started_at"`
	UpdatedAt       string       `json:"updated_at"`
	Delivered       int          `json:"delivered"`
	NotTaken        int          `json:"not_taken"`      // deliveries that failed
	StoppedGroups   int          `json:"stopped_groups"` // groups that asked for privacy
	Dropped         map[drop]int `json:"dropped"`
}

func newState(path string) *state {
	return &state{path: path, now: stateFields{StartedAt: stamp(), Dropped: map[drop]int{}}}
}

func stamp() string { return time.Now().UTC().Format(time.RFC3339) }

// lastSaved is the last time that a run saved the state file, or zero. The
// next run reports the time between as a hole.
func lastSaved(path string) time.Time {
	raw, err := os.ReadFile(path)
	if err != nil {
		return time.Time{}
	}
	var before stateFields
	if json.Unmarshal(raw, &before) != nil {
		return time.Time{}
	}
	at, err := time.Parse(time.RFC3339, before.UpdatedAt)
	if err != nil || at.After(time.Now()) {
		return time.Time{}
	}
	return at
}

func (s *state) connected(yes bool) {
	s.mu.Lock()
	s.now.Connected = yes
	if yes {
		s.now.LastConnectedAt = stamp()
	}
	s.mu.Unlock()
	s.save()
}

func (s *state) failed(code string) {
	s.mu.Lock()
	s.now.LastError = code
	s.mu.Unlock()
	s.save()
}

func (s *state) delivered() {
	s.mu.Lock()
	s.now.Delivered++
	s.mu.Unlock()
}

func (s *state) notTaken(code string) {
	s.mu.Lock()
	s.now.NotTaken++
	s.now.LastError = code
	s.mu.Unlock()
}

func (s *state) dropped(reason drop) {
	s.mu.Lock()
	s.now.Dropped[reason]++
	s.mu.Unlock()
}

func (s *state) stoppedGroups(n int) {
	s.mu.Lock()
	s.now.StoppedGroups = n
	s.mu.Unlock()
	s.save()
}

// save writes the file whole. A failure is not fatal: the file is only for
// people to read.
func (s *state) save() {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.now.UpdatedAt = stamp()
	raw, err := json.MarshalIndent(s.now, "", "  ")
	if err != nil {
		return
	}
	next := s.path + ".new"
	if os.WriteFile(next, append(raw, '\n'), 0o600) == nil {
		_ = os.Rename(next, s.path)
	}
}
