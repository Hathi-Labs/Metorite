package main

import (
	"bytes"
	"context"
	"database/sql"
	"errors"
	"io"
	"net/url"
	"os"
	"time"

	"github.com/ncruces/go-sqlite3"
	"github.com/ncruces/go-sqlite3/driver"
	_ "github.com/ncruces/go-sqlite3/vfs/xts" // registers the encrypting file system
	"go.mau.fi/whatsmeow/store/sqlstore"
	waLog "go.mau.fi/whatsmeow/util/log"
)

const storeFile = "session.db"

var (
	errStoreKey   = errors.New("the session store does not open with this key")
	errStoreOpen  = errors.New("the session store does not open")
	errStorePlain = errors.New("the session store is not encrypted")
	errStoreOrg   = errors.New("the session store belongs to another org")
)

// sessionStore holds the keys of one linked device, and each message that the
// gateway has not taken yet. Each org has its own store, in its own folder
// (devices/<org>/session.db). The file is AES-256-XTS at rest (TR6): a copy of
// it says nothing without the key. XTS does not prove that nobody changed the
// file. So the store also records its org, and openDeviceStore refuses a
// store whose org is not the org of its folder.
type sessionStore struct {
	*sqlstore.Container
	db *sql.DB
}

func openStore(ctx context.Context, path, key string, log waLog.Logger) (*sessionStore, error) {
	if isPlain(path) {
		return nil, errStorePlain
	}
	dsn := (&url.URL{Scheme: "file", Path: path, RawQuery: "vfs=xts"}).String()
	db, err := driver.Open(dsn, func(c *sqlite3.Conn) error {
		// The key comes before any other statement, and it never enters the DSN.
		if err := c.Exec("PRAGMA hexkey='" + key + "'"); err != nil {
			return err
		}
		return c.Exec("PRAGMA temp_store=memory; PRAGMA foreign_keys=on; PRAGMA journal_mode=wal; PRAGMA synchronous=FULL")
	})
	if err != nil {
		return nil, errStoreOpen
	}
	// Each connection holds its own memory, and one process holds a store for
	// each org. README.md gives the measured memory.
	db.SetMaxOpenConns(4)
	s := &sessionStore{Container: sqlstore.NewWithDB(db, "sqlite3", log), db: db}
	if err := s.prepare(ctx); err != nil {
		_ = s.Close()
		// The driver's own text stays out: it may quote a statement.
		if errors.Is(err, sqlite3.NOTADB) {
			return nil, errStoreKey
		}
		return nil, errStoreOpen
	}
	// SQLite ignores a pragma that it does not know. So a lost `vfs=xts` gives
	// a readable file and no error.
	if isPlain(path) {
		_ = s.Close()
		return nil, errStorePlain
	}
	return s, nil
}

func (s *sessionStore) prepare(ctx context.Context) error {
	if err := s.Upgrade(ctx); err != nil {
		return err
	}
	if _, err := s.db.ExecContext(ctx, `CREATE TABLE IF NOT EXISTS stopped_groups (group_id TEXT PRIMARY KEY)`); err != nil {
		return err
	}
	if _, err := s.db.ExecContext(ctx, `CREATE TABLE IF NOT EXISTS answered (group_id TEXT NOT NULL, message_id TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY (group_id, message_id))`); err != nil {
		return err
	}
	for _, table := range directTables {
		if _, err := s.db.ExecContext(ctx, table); err != nil {
			return err
		}
	}
	_, err := s.db.ExecContext(ctx, `CREATE TABLE IF NOT EXISTS device_org (one INTEGER PRIMARY KEY CHECK (one = 1), org TEXT NOT NULL)`)
	return err
}

// openDeviceStore opens the store of one org. With claim, a store that names
// no org yet takes this one: a new pairing and the move of `adopt` do that.
// Else the store must name the org of its folder.
func openDeviceStore(ctx context.Context, path, org, key string, claim bool, log waLog.Logger) (*sessionStore, error) {
	if !orgShape.MatchString(org) {
		return nil, errStoreOrg
	}
	s, err := openStore(ctx, path, key, log)
	if err != nil {
		return nil, err
	}
	have, err := s.org(ctx)
	switch {
	case err != nil:
		err = errStoreOpen
	case have == "" && claim:
		if _, werr := s.db.ExecContext(ctx, `INSERT INTO device_org (one, org) VALUES (1, ?)`, org); werr != nil {
			err = errStoreOpen
		}
	case have != org:
		err = errStoreOrg
	}
	if err != nil {
		_ = s.Close()
		return nil, err
	}
	return s, nil
}

// org is the org that the store records, or empty.
func (s *sessionStore) org(ctx context.Context) (string, error) {
	var org string
	err := s.db.QueryRowContext(ctx, `SELECT org FROM device_org WHERE one = 1`).Scan(&org)
	if errors.Is(err, sql.ErrNoRows) {
		return "", nil
	}
	return org, err
}

// stopGroup keeps a group that asked for privacy, so that a restart does not
// read it again.
func (s *sessionStore) stopGroup(ctx context.Context, group string) error {
	_, err := s.db.ExecContext(ctx, `INSERT INTO stopped_groups VALUES (?) ON CONFLICT DO NOTHING`, group)
	return err
}

// resumeGroup reads a stopped group again. One member can stop a group, so
// the owner needs a way back that keeps the pairing. It answers false when
// the group was not stopped.
func (s *sessionStore) resumeGroup(ctx context.Context, group string) (bool, error) {
	res, err := s.db.ExecContext(ctx, `DELETE FROM stopped_groups WHERE group_id = ?`, group)
	if err != nil {
		return false, err
	}
	n, err := res.RowsAffected()
	return n > 0, err
}

func (s *sessionStore) stoppedGroups(ctx context.Context) (map[string]bool, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT group_id FROM stopped_groups`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[string]bool{}
	for rows.Next() {
		var group string
		if err := rows.Scan(&group); err != nil {
			return nil, err
		}
		out[group] = true
	}
	return out, rows.Err()
}

// markAnswered writes that Mira answers a message, before the answer goes. It
// gives true for the first time only. synchronous=FULL makes the mark outlive a
// loss of power. A mark goes after a day, long after the message is too old.
func (s *sessionStore) markAnswered(ctx context.Context, group, message string, now time.Time) (bool, error) {
	if _, err := s.db.ExecContext(ctx, `DELETE FROM answered WHERE at < ?`, now.Add(-answeredFor).Unix()); err != nil {
		return false, err
	}
	res, err := s.db.ExecContext(ctx, `INSERT INTO answered VALUES (?, ?, ?) ON CONFLICT DO NOTHING`, group, message, now.Unix())
	if err != nil {
		return false, err
	}
	n, err := res.RowsAffected()
	return n == 1, err
}

// isPlain says whether the file starts as an ordinary sqlite file does.
func isPlain(path string) bool {
	f, err := os.Open(path)
	if err != nil {
		return false
	}
	defer f.Close()
	head := make([]byte, 16)
	_, err = io.ReadFull(f, head)
	return err == nil && bytes.Equal(head, []byte("SQLite format 3\x00"))
}
