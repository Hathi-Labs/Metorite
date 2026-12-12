package main

import (
	"context"
	"errors"
	"os"
	"path/filepath"

	waLog "go.mau.fi/whatsmeow/util/log"
)

// adopt moves the one device of the old layout (<state>/session.db) into the
// folder of an org (<state>/devices/<org>/). The store keeps its key and its
// pairing, and it records the org. The unit must be stopped: the caller holds
// the lock of the state folder.
//
// At its next start the service sends `paired` and then `connected` for that
// org. The `connected` of an org with no device row makes the row
// (team_chats.md section 7.12.2 rule 10).
func adopt(ctx context.Context, c config, org string, log waLog.Logger) error {
	if !orgShape.MatchString(org) {
		return errors.New("the org id is not a lowercase UUID")
	}
	old := filepath.Join(c.stateDir, storeFile)
	if _, err := os.Stat(old); err != nil {
		return errors.New("there is no store of the old layout to move")
	}
	dir := filepath.Join(c.stateDir, devicesDir, org)
	if _, err := os.Lstat(dir); err == nil {
		return errors.New("that org has a device folder already")
	}
	s, err := openDeviceStore(ctx, old, org, c.storeKey, true, log)
	if err != nil {
		return err
	}
	self, err := s.GetFirstDevice(ctx)
	if err != nil || self.ID == nil {
		_ = s.Close()
		return errors.New("the old store holds no paired device")
	}
	want := self.ID.String()
	// Close writes the journal into the file, so the move takes one file.
	if err := s.Close(); err != nil {
		return errStoreOpen
	}
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return errors.New("the device folder does not open")
	}
	for _, name := range []string{storeFile, storeFile + "-wal", storeFile + "-shm", stateFile} {
		from := filepath.Join(c.stateDir, name)
		if _, err := os.Stat(from); err != nil {
			continue
		}
		if err := os.Rename(from, filepath.Join(dir, name)); err != nil {
			return errors.New("the move did not end. Copy the backup back before a new try")
		}
	}
	// The proof: the moved store opens for its org, with the same device.
	moved, err := openDeviceStore(ctx, storePath(dir), org, c.storeKey, false, log)
	if err != nil {
		return err
	}
	defer moved.Close()
	again, err := moved.GetFirstDevice(ctx)
	if err != nil || again.ID == nil || again.ID.String() != want {
		return errors.New("the moved store does not hold the same device")
	}
	return nil
}
