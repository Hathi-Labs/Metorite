package main

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

// The three tables of the direct messages (WN-10), in the encrypted store of one
// device. None of them holds a text. A logout deletes them with the store.
var directTables = []string{
	`CREATE TABLE IF NOT EXISTS direct_on (one INTEGER PRIMARY KEY CHECK (one = 1))`,
	`CREATE TABLE IF NOT EXISTS direct_people (address TEXT PRIMARY KEY, phone TEXT NOT NULL UNIQUE, heard_at INTEGER NOT NULL)`,
	`CREATE TABLE IF NOT EXISTS direct_sent (id TEXT PRIMARY KEY, phone TEXT NOT NULL, kind TEXT NOT NULL, at INTEGER NOT NULL)`,
}

// isDirectOn reads the mark. A store that does not answer reads as off.
func (s *sessionStore) isDirectOn(ctx context.Context) bool {
	var n int
	err := s.db.QueryRowContext(ctx, `SELECT count(*) FROM direct_on`).Scan(&n)
	return err == nil && n == 1
}

func (s *sessionStore) setDirectOn(ctx context.Context, on bool) error {
	statement := `DELETE FROM direct_on`
	if on {
		statement = `INSERT INTO direct_on (one) VALUES (1) ON CONFLICT DO NOTHING`
	}
	_, err := s.db.ExecContext(ctx, statement)
	return err
}

// directPerson gives the phone of a linked sender, or nothing. Only the address
// counts: a phone number can get a new holder, and that person has another LID.
func (s *sessionStore) directPerson(ctx context.Context, address string) (string, error) {
	var known string
	err := s.db.QueryRowContext(ctx, `SELECT phone FROM direct_people WHERE address = ?`, address).Scan(&known)
	if errors.Is(err, sql.ErrNoRows) {
		return "", nil
	}
	return known, err
}

// keepDirectPerson keeps a person and the time of the last message. A phone has
// one address and an address has one phone, so an older row of either one goes.
// A message that WhatsApp gives again late never makes the time earlier.
func (s *sessionStore) keepDirectPerson(ctx context.Context, address, phone string, wrote time.Time) error {
	return s.inOne(ctx, func(tx *sql.Tx) error {
		// A write comes first, so the transaction waits for its turn. One that
		// reads first fails when whatsmeow writes between the two.
		if _, err := tx.ExecContext(ctx, `DELETE FROM direct_people WHERE phone = ? AND address <> ?`, phone, address); err != nil {
			return err
		}
		var heard int64
		if err := tx.QueryRowContext(ctx, `SELECT coalesce(max(heard_at), 0) FROM direct_people WHERE address = ?`, address).Scan(&heard); err != nil {
			return err
		}
		if _, err := tx.ExecContext(ctx, `DELETE FROM direct_people WHERE address = ?`, address); err != nil {
			return err
		}
		_, err := tx.ExecContext(ctx, `INSERT INTO direct_people (address, phone, heard_at) VALUES (?, ?, ?)`, address, phone, max(heard, wrote.UnixMilli()))
		return err
	})
}

func (s *sessionStore) dropDirectPerson(ctx context.Context, address string) error {
	_, err := s.db.ExecContext(ctx, `DELETE FROM direct_people WHERE address = ?`, address)
	return err
}

// markDirect checks each rule of one send, and marks its id. It gives the
// address, or the code of the refusal. The caller holds the lock of the sends,
// so no other send comes between the check and the mark.
func (s *sessionStore) markDirect(ctx context.Context, id, phone, kind string, now time.Time) (to, why string, err error) {
	at := now.UnixMilli()
	err = s.inOne(ctx, func(tx *sql.Tx) error {
		if _, err := tx.ExecContext(ctx, `DELETE FROM direct_sent WHERE at < ?`, now.Add(-sentFor).UnixMilli()); err != nil {
			return err
		}
		var known, last, all, nudges, his, hisNudges int64
		// A time in the future is a clock that went back. It counts, so the
		// limits then refuse too much and never too little.
		if err := tx.QueryRowContext(ctx, `SELECT
			coalesce(sum(id = ?1), 0), coalesce(max(at), 0),
			coalesce(sum(at > ?2), 0), coalesce(sum(at > ?2 AND kind = 'nudge'), 0),
			coalesce(sum(at > ?2 AND phone = ?3), 0), coalesce(sum(at > ?2 AND phone = ?3 AND kind = 'nudge'), 0)
			FROM direct_sent`, id, now.Add(-oneDay).UnixMilli(), phone,
		).Scan(&known, &last, &all, &nudges, &his, &hisNudges); err != nil {
			return err
		}
		if known > 0 {
			why = "sent"
			return nil
		}
		var heard int64
		switch err := tx.QueryRowContext(ctx, `SELECT address, heard_at FROM direct_people WHERE phone = ?`, phone).Scan(&to, &heard); {
		case errors.Is(err, sql.ErrNoRows):
			why = "not_linked"
			return nil
		case err != nil:
			return err
		}
		gap := answerGap
		if kind == kindNudge {
			gap = nudgeGap
		}
		switch {
		case kind == kindAnswer && at-heard > oneDay.Milliseconds():
			why = "no_message"
		case all >= deviceSends, his >= personSends,
			kind == kindNudge && (nudges >= deviceNudges || hisNudges >= personNudges):
			why = "day_limit"
		case at-last < gap.Milliseconds():
			why = "too_soon"
		default:
			_, err := tx.ExecContext(ctx, `INSERT INTO direct_sent (id, phone, kind, at) VALUES (?, ?, ?, ?)`, id, phone, kind, at)
			return err
		}
		return nil
	})
	return to, why, err
}

// inOne runs one transaction.
func (s *sessionStore) inOne(ctx context.Context, run func(tx *sql.Tx) error) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()
	if err := run(tx); err != nil {
		return err
	}
	return tx.Commit()
}
