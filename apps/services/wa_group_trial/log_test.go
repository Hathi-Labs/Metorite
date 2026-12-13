package main

import (
	"errors"
	"log"
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
)

// Done-when 8: the lines of the library show their numbers, and no text,
// name, phone, JID or QR.
func TestTheLogLinesShowNumbersOnly(t *testing.T) {
	jid := types.NewJID("919811111111", types.DefaultUserServer)
	group := types.NewJID("919822222222-1400000000", types.GroupServer)
	for pattern, c := range map[string]struct {
		args []any
		want string
	}{
		"%d duplicate contacts found in PutAllContactNames": {[]any{3}, "3 duplicate contacts found in PutAllContactNames"},
		"Handler for %s failed":                             {[]any{types.MessageID("3EB0CANARY")}, "Handler for <x> failed"},
		"Failed to send receipt for %s to %s: %v":           {[]any{"3EB0CANARY", jid, errors.New("CANARY " + jid.String())}, "Failed to send receipt for <x> to <x>: <err>"},
		"Got %d/%d items, retry %t after %s":                {[]any{int64(2), uint16(5), true, 1500 * time.Millisecond}, "Got 2/5 items, retry true after 1.5s"},
		"Name of %+v is %q in %v, %5.2f%% done":             {[]any{jid, "CANARY name", group, 12.5}, "Name of <x> is <x> in <x>, 12.5% done"},
		"A QR code %s":                                      {[]any{"2@CANARY-QR"}, "A QR code <x>"},
		"Bytes %x and a type %T":                            {[]any{[]byte("CANARY"), jid}, "Bytes <x> and a type <x>"},
		"No value %s and %d":                                {[]any{"CANARY"}, "No value <x> and <?>"},
		"A reason %d":                                       {[]any{events.ConnectFailureReason(401)}, "A reason <x>"},
	} {
		out := &syncBuffer{}
		quiet := quietLog{log.New(out, "", 0)}
		quiet.Warnf(pattern, c.args...)
		quiet.Sub("CANARY").Errorf(pattern, c.args...)
		quiet.Infof(pattern, c.args...)
		quiet.Debugf(pattern, c.args...)
		want := "whatsmeow: " + c.want + "\n"
		if got := out.String(); got != want+want {
			t.Errorf("%q:\n got %q\nwant %q", pattern, got, want+want)
		}
		for _, secret := range []string{"CANARY", "919811111111", "919822222222", "@s.whatsapp.net", "@g.us"} {
			if strings.Contains(out.String(), secret) {
				t.Errorf("%q: the log holds %q", pattern, secret)
			}
		}
	}
}
