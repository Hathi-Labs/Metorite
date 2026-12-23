package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"slices"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types/events"
	"google.golang.org/protobuf/proto"
)

const noteID = "3EB0000001" // the id of groupEvent

// aNote is a voice note as WhatsApp gives it.
func aNote(change ...func(*waE2E.AudioMessage)) *waE2E.Message {
	a := &waE2E.AudioMessage{
		PTT: proto.Bool(true), Seconds: proto.Uint32(12), FileLength: proto.Uint64(9),
		DirectPath: proto.String("/v/secret-path"), MediaKey: bytes.Repeat([]byte{7}, 32),
		FileSHA256: bytes.Repeat([]byte{8}, 32), FileEncSHA256: bytes.Repeat([]byte{9}, 32),
	}
	for _, c := range change {
		c(a)
	}
	return &waE2E.Message{AudioMessage: a}
}

func gives(data string) func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
	return func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) { return []byte(data), nil }
}

func (d *door) spoke() []voiceBody {
	d.mu.Lock()
	defer d.mu.Unlock()
	return slices.Clone(d.voices)
}

func (d *door) says(change func()) {
	d.mu.Lock()
	defer d.mu.Unlock()
	change()
}

// idle waits until no note of the relay waits or runs.
func (b *bench) idle(t *testing.T) {
	t.Helper()
	eventually(t, "the end of each note", func() bool {
		b.notesMu.Lock()
		defer b.notesMu.Unlock()
		return len(b.notes) == 0
	})
}

func TestANoteThatTheGatewayAsksForReachesIt(t *testing.T) {
	d := newDoor(t, 200)
	d.ask = []string{noteID}
	b := newBench(t, d.URL)
	b.device.download = gives("the audio")
	if !b.onEvent(groupEvent(aNote())) {
		t.Fatal("the message was not acknowledged")
	}
	b.idle(t)
	got := d.spoke()
	if len(got) != 1 || got[0].ID != noteID || got[0].GroupID != testGroup.String() ||
		got[0].Device != testOwnID || string(got[0].Audio) != "the audio" || got[0].TooLong {
		t.Fatalf("the gateway got %+v", got)
	}
	if d.voiceOrgs[0] != testOrg {
		t.Errorf("the org of the note is %s", d.voiceOrgs[0])
	}
	if n := b.counts(); n.VoiceSent != 1 || n.VoiceLost != 0 || n.Delivered != 1 {
		t.Errorf("the counts are %+v", n)
	}
}

// With no request of the gateway, the service downloads nothing.
func TestNothingElseIsDownloaded(t *testing.T) {
	file := func(m *waE2E.Message) *waE2E.Message { return m }
	for name, c := range map[string]struct {
		ask     []string
		message *waE2E.Message
	}{
		"no request":                 {nil, aNote()},
		"a request for another id":   {[]string{"3EB0OTHER"}, aNote()},
		"a text":                     {[]string{noteID}, textOf("hello")},
		"a song":                     {[]string{noteID}, aNote(func(a *waE2E.AudioMessage) { a.PTT = nil })},
		"a picture":                  {[]string{noteID}, file(&waE2E.Message{ImageMessage: &waE2E.ImageMessage{}})},
		"a document":                 {[]string{noteID}, file(&waE2E.Message{DocumentMessage: &waE2E.DocumentMessage{}})},
		"a note with no key":         {[]string{noteID}, aNote(func(a *waE2E.AudioMessage) { a.MediaKey = nil })},
		"a note with no path":        {[]string{noteID}, aNote(func(a *waE2E.AudioMessage) { a.DirectPath = nil })},
		"a note with no hash":        {[]string{noteID}, aNote(func(a *waE2E.AudioMessage) { a.FileSHA256 = nil })},
		"a note with no cipher hash": {[]string{noteID}, aNote(func(a *waE2E.AudioMessage) { a.FileEncSHA256 = nil })},
		"a note with one hash twice": {[]string{noteID}, aNote(func(a *waE2E.AudioMessage) { a.FileEncSHA256 = a.FileSHA256 })},
	} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			d.ask = c.ask
			b := newBench(t, d.URL)
			b.device.download = gives("the audio")
			if !b.onEvent(groupEvent(c.message)) {
				t.Fatal("the message was not acknowledged")
			}
			b.idle(t)
			if b.device.did() != "" || len(d.spoke()) != 0 || len(d.got()) != 1 {
				t.Errorf("the device did %q, and the gateway got %d notes", b.device.did(), len(d.spoke()))
			}
		})
	}
}

func TestANoteOverALimitSendsNoAudio(t *testing.T) {
	big := func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
		return make([]byte, maxVoiceBytes+1), nil
	}
	cut := func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
		return nil, errors.Join(errors.New("failed"), errTooLong)
	}
	for name, c := range map[string]struct {
		message  *waE2E.Message
		download func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error)
		did      string
	}{
		"the claimed time": {aNote(func(a *waE2E.AudioMessage) { a.Seconds = proto.Uint32(maxVoiceSeconds + 1) }), nil, ""},
		"the claimed size": {aNote(func(a *waE2E.AudioMessage) { a.FileLength = proto.Uint64(maxVoiceBytes + 1) }), nil, ""},
		"the real bytes":   {aNote(), big, "download"},
		"a cut download":   {aNote(), cut, "download"},
	} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			d.ask = []string{noteID}
			b := newBench(t, d.URL)
			b.device.download = c.download
			b.onEvent(groupEvent(c.message))
			b.idle(t)
			if got := d.spoke(); len(got) != 1 || !got[0].TooLong || got[0].Audio != nil {
				t.Fatalf("the gateway got %d notes", len(got))
			}
			if b.device.did() != c.did {
				t.Errorf("the device did %q", b.device.did())
			}
		})
	}
}

// The two bodies are the plain texts of voice.schema.json: one of `audio` and
// `too_long`, and never both.
func TestTheBodyOfANote(t *testing.T) {
	for want, body := range map[string]voiceBody{
		`{"device":"d","group_id":"g","id":"i","audio":"AQI="}`:  {Device: "d", GroupID: "g", ID: "i", Audio: []byte{1, 2}},
		`{"device":"d","group_id":"g","id":"i","too_long":true}`: {Device: "d", GroupID: "g", ID: "i", TooLong: true},
	} {
		if raw, _ := json.Marshal(body); string(raw) != want {
			t.Errorf("got %s", raw)
		}
	}
}

// A slow note holds no message, and no answer of the voice path makes the
// device leave WhatsApp.
func TestANoteNeverHoldsTheLine(t *testing.T) {
	for _, status := range []int{200, 401, 404, 413, 422, 500, 503} {
		d := newDoor(t, 200)
		d.ask, d.voiceAnswer = []string{noteID}, status
		b := newBench(t, d.URL)
		open := make(chan struct{})
		b.device.download = func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
			<-open
			return []byte("x"), nil
		}
		b.onEvent(groupEvent(aNote()))
		d.says(func() { d.ask = nil })
		if !b.onEvent(groupEvent(textOf("the next one"))) || len(d.got()) != 2 {
			t.Errorf("%d: the note held the next message", status)
		}
		close(open)
		b.idle(t)
		if len(d.spoke()) != 1 || b.device.did() != "download" {
			t.Errorf("%d: %d requests, and the device did %q", status, len(d.spoke()), b.device.did())
		}
		if n := b.counts(); (n.VoiceSent == 1) != (status == 200) || (n.VoiceLost == 1) == (status == 200) {
			t.Errorf("%d: the counts are %+v", status, n)
		}
	}
}

func TestAFailedDownloadIsDropped(t *testing.T) {
	const secret = "https://media.example/v/secret-path"
	d := newDoor(t, 200)
	d.ask = []string{noteID}
	b := newBench(t, d.URL)
	b.device.download = func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
		return nil, errors.New("could not get " + secret)
	}
	b.onEvent(groupEvent(aNote()))
	b.idle(t)
	if n := b.counts(); len(d.spoke()) != 0 || n.VoiceLost != 1 || n.LastVoiceError != "download" {
		t.Errorf("%d requests, and the counts are %+v", len(d.spoke()), n)
	}
	saved, err := os.ReadFile(b.state.path)
	if err != nil {
		t.Fatal(err)
	}
	for _, place := range []string{b.out.String(), string(saved)} {
		for _, bad := range []string{"secret-path", noteID, testGroup.User} {
			if strings.Contains(place, bad) {
				t.Errorf("%q left the process", bad)
			}
		}
	}
}

// The key and the path of a file go to nobody.
func TestTheGatewayGetsNoKeyOfAFile(t *testing.T) {
	d := newDoor(t, 200)
	b := newBench(t, d.URL)
	b.onEvent(groupEvent(aNote()))
	raw, err := json.Marshal(batch{Messages: []message{{ID: "A"}}, note: noteOf("A", aNote())})
	if err != nil || strings.Contains(string(raw), "secret-path") || strings.Contains(string(raw), "note") {
		t.Errorf("the body is %s", raw)
	}
	if got := d.got(); len(got) != 1 || got[0].note != nil {
		t.Errorf("the gateway got %+v", got)
	}
}

func TestADeleteEndsTheFetch(t *testing.T) {
	for name, taken := range map[string]bool{"the gateway took it": true, "the gateway refused it": false} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			d.ask = []string{"3EB0TARGET"}
			b := newBench(t, d.URL)
			open, begun := make(chan struct{}), make(chan struct{})
			b.device.download = func(ctx context.Context, _ whatsmeow.DownloadableMessage) ([]byte, error) {
				close(begun)
				select {
				case <-ctx.Done():
					return nil, ctx.Err()
				case <-open:
					return []byte("x"), nil
				}
			}
			e := groupEvent(aNote())
			e.Info.ID = "3EB0TARGET"
			b.onEvent(e)
			<-begun
			d.says(func() {
				if d.ask = nil; taken {
					d.gone = []string{noteID}
				}
			})
			if !b.onEvent(groupEvent(revoked())) {
				t.Fatal("the delete did not pass")
			}
			if !taken {
				close(open)
			}
			b.idle(t)
			if sent := len(d.spoke()) == 1; sent == taken {
				t.Errorf("the note was sent: %v", sent)
			}
		})
	}
}

func TestAStoppedGroupGetsNoFetch(t *testing.T) {
	d := newDoor(t, 200)
	d.ask = []string{noteID}
	b := newBench(t, d.URL)
	b.device.download = gives("the audio")
	// Each place is taken, so the note waits.
	for range voiceSlots {
		b.gateway.voice <- struct{}{}
	}
	b.onEvent(groupEvent(aNote()))
	b.onEvent(privacyOn())
	for range voiceSlots {
		<-b.gateway.voice
	}
	b.idle(t)
	if b.device.did() != "" || b.counts().LastVoiceError != "group_stopped" {
		t.Errorf("the device did %q, and the code is %q", b.device.did(), b.counts().LastVoiceError)
	}
}

func TestTheEndOfADeviceEndsItsNotes(t *testing.T) {
	d := newDoor(t, 200)
	d.ask = []string{noteID}
	b := newBench(t, d.URL)
	ctx, end := context.WithCancel(b.ctx)
	b.ctx = ctx
	begun := make(chan struct{})
	b.device.download = func(ctx context.Context, _ whatsmeow.DownloadableMessage) ([]byte, error) {
		close(begun)
		<-ctx.Done()
		return []byte("x"), nil
	}
	b.onEvent(groupEvent(aNote()))
	<-begun
	end()
	b.idle(t)
	if len(d.spoke()) != 0 || len(b.gateway.voice) != 0 {
		t.Errorf("%d notes passed, and %d places are taken", len(d.spoke()), len(b.gateway.voice))
	}
}

// Two devices share the places of the process.
func TestTwoNotesRunAtOneTime(t *testing.T) {
	d := newDoor(t, 200)
	one, two := newBench(t, d.URL), newBench(t, d.URL)
	two.gateway = one.gateway
	var now, most atomic.Int64
	download := func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
		n := now.Add(1)
		for m := most.Load(); n > m && !most.CompareAndSwap(m, n); m = most.Load() {
		}
		time.Sleep(20 * time.Millisecond)
		now.Add(-1)
		return []byte("x"), nil
	}
	var wait sync.WaitGroup
	for _, b := range []*bench{one, two} {
		b.device.download = download
		wait.Go(func() {
			for _, id := range []string{"A", "B", "C"} {
				b.startNote(testGroup.String(), noteOf(id, aNote()))
			}
		})
	}
	wait.Wait()
	one.idle(t)
	two.idle(t)
	if len(d.spoke()) != 6 || most.Load() != voiceSlots {
		t.Errorf("%d notes passed, %d at one time", len(d.spoke()), most.Load())
	}
}

// Two large notes at one time would take the memory of the unit. A small note
// passes beside a large one.
func TestALargeNoteRunsAlone(t *testing.T) {
	large := func(a *waE2E.AudioMessage) { a.FileLength = proto.Uint64(largeVoiceBytes + 1) }
	unknown := func(a *waE2E.AudioMessage) { a.FileLength = nil }
	d := newDoor(t, 200)
	b, second, third := newBench(t, d.URL), newBench(t, d.URL), newBench(t, d.URL)
	second.gateway, third.gateway = b.gateway, b.gateway
	open := make(chan struct{})
	var mu sync.Mutex
	var limits []int64
	download := func(ctx context.Context, _ whatsmeow.DownloadableMessage) ([]byte, error) {
		mu.Lock()
		limits = append(limits, ctx.Value(cappedKey{}).(int64))
		mu.Unlock()
		<-open
		return []byte("x"), nil
	}
	b.device.download, second.device.download, third.device.download = download, download, download
	seen := func() []int64 {
		mu.Lock()
		defer mu.Unlock()
		return slices.Sorted(slices.Values(limits))
	}
	b.startNote(testGroup.String(), noteOf("A", aNote(large)))
	eventually(t, "the large note", func() bool { return len(seen()) == 1 })
	second.startNote(testGroup.String(), noteOf("B", aNote(unknown)))
	time.Sleep(30 * time.Millisecond)
	third.startNote(testGroup.String(), noteOf("C", aNote()))
	eventually(t, "the small note", func() bool { return len(seen()) == 2 })
	time.Sleep(30 * time.Millisecond)
	if got := seen(); !slices.Equal(got, []int64{9 + cipherExtra, largeVoiceBytes + 1 + cipherExtra}) {
		t.Errorf("the limits of the downloads that run are %v", got)
	}
	close(open)
	for _, each := range []*bench{b, second, third} {
		each.idle(t)
	}
	if got := seen(); len(got) != 3 || got[2] != maxVoiceBytes+cipherExtra {
		t.Errorf("the limits are %v", got)
	}
}

// A member who sends many notes holds up no other org.
func TestOneDeviceTakesOnePlace(t *testing.T) {
	d := newDoor(t, 200)
	busy, calm := newBench(t, d.URL), newBench(t, d.URL)
	calm.gateway = busy.gateway
	open := make(chan struct{})
	busy.device.download = func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
		<-open
		return []byte("x"), nil
	}
	calm.device.download = gives("x")
	for i := range 10 {
		busy.startNote(testGroup.String(), noteOf(strings.Repeat("A", i+1), aNote()))
	}
	eventually(t, "the first note", func() bool { return len(busy.gateway.voice) == 1 })
	calm.startNote(testGroup.String(), noteOf("B", aNote()))
	eventually(t, "the note of the calm org", func() bool { return calm.counts().VoiceSent == 1 })
	if n := len(busy.gateway.voice); n != 1 {
		t.Errorf("the busy org has %d places", n)
	}
	close(open)
	busy.idle(t)
}

// The end of a device leaves its request at the gateway alone, because the
// gateway keeps its place too. The old run writes no state after its end.
func TestTheEndOfADeviceDoesNotCutARequest(t *testing.T) {
	d := newDoor(t, 200)
	d.ask, d.voiceGate = []string{noteID}, make(chan struct{})
	b := newBench(t, d.URL)
	ctx, end := context.WithCancel(b.ctx)
	b.ctx = ctx
	b.device.download = gives("x")
	b.onEvent(groupEvent(aNote()))
	eventually(t, "the request", func() bool { return len(d.spoke()) == 1 })
	end()
	time.Sleep(30 * time.Millisecond)
	if len(b.gateway.voice) != 1 {
		t.Error("the note gave its place away while the gateway works")
	}
	close(d.voiceGate)
	b.idle(t)
	if n := b.counts(); n.VoiceSent != 0 || n.VoiceLost != 0 {
		t.Errorf("the old run counted %+v", n)
	}
}

func TestTheNotesOfADeviceHaveALimit(t *testing.T) {
	b := newBench(t, newDoor(t, 200).URL)
	b.device.download = gives("x")
	for range voiceSlots {
		b.gateway.voice <- struct{}{}
	}
	for i := range maxNotes + 3 {
		b.startNote(testGroup.String(), noteOf(strings.Repeat("A", i+1), aNote()))
	}
	// The same note again takes no second place.
	b.startNote(testGroup.String(), noteOf("A", aNote()))
	if n := b.counts(); n.VoiceLost != 3 || n.LastVoiceError != "queue_full" {
		t.Errorf("the counts are %+v", n)
	}
	for range voiceSlots {
		<-b.gateway.voice
	}
	b.idle(t)
	if n := b.counts(); n.VoiceSent != maxNotes {
		t.Errorf("%d notes passed", n.VoiceSent)
	}
}

// A message that waited in a hold asks for its note after the hold too, and
// only when WhatsApp is there again: whatsmeow needs the connection for it.
func TestANoteOfAHeldMessageIsFetched(t *testing.T) {
	d := newDoor(t, 503)
	d.ask = []string{noteID}
	b := newBench(t, d.URL)
	b.device.download = gives("x")
	b.pause = func(int) time.Duration { d.answer.Store(200); return time.Millisecond }
	b.onEvent(groupEvent(aNote()))
	eventually(t, "the end of the hold", func() bool { return strings.HasSuffix(b.device.did(), " connect") && len(d.got()) == 2 })
	time.Sleep(30 * time.Millisecond)
	if got := b.device.did(); strings.Contains(got, "download") || len(d.spoke()) != 0 || len(b.gateway.voice) != 0 {
		t.Fatalf("the note did not wait for WhatsApp: %s", got)
	}
	b.onEvent(&events.Connected{})
	eventually(t, "the note", func() bool { return len(d.spoke()) == 1 })
	b.idle(t)
	if b.afterHold() != nil {
		t.Error("the hold did not end")
	}
}

// The stop of a group counts after the download too.
func TestAGroupThatStopsDuringTheDownloadSendsNoAudio(t *testing.T) {
	d := newDoor(t, 200)
	d.ask = []string{noteID}
	b := newBench(t, d.URL)
	b.device.download = func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
		b.groups.Lock()
		defer b.groups.Unlock()
		b.stopped[testGroup.String()] = true
		return []byte("x"), nil
	}
	b.onEvent(groupEvent(aNote()))
	b.idle(t)
	if n := b.counts(); len(d.spoke()) != 0 || n.LastVoiceError != "group_stopped" {
		t.Errorf("%d notes passed, and the counts are %+v", len(d.spoke()), n)
	}
}

// The media client of whatsmeow reads a file whole. The limit is on the bytes
// of the voice note only: whatsmeow gets its own files through it too.
func TestADownloadIsCut(t *testing.T) {
	const limit = 100_000
	var size atomic.Int64
	var claims atomic.Bool
	from := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		if !claims.Load() {
			w.(http.Flusher).Flush() // no Content-Length
		}
		_, _ = w.Write(make([]byte, size.Load()))
	}))
	defer from.Close()
	client := mediaClient(http.DefaultTransport)
	for _, c := range []struct {
		size   int64
		claims bool
		ours   bool
		cut    bool
	}{
		{limit, false, true, false},
		{limit + 1, false, true, true},
		{limit + 1, true, true, true},
		{limit + 1, false, false, false},
	} {
		size.Store(c.size)
		claims.Store(c.claims)
		ctx := context.Background()
		if c.ours {
			ctx = context.WithValue(ctx, cappedKey{}, int64(limit))
		}
		req, _ := http.NewRequestWithContext(ctx, http.MethodGet, from.URL, nil)
		res, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		got, err := io.ReadAll(res.Body)
		_ = res.Body.Close()
		// whatsmeow asks no second host after a context.Canceled.
		if errors.Is(err, errTooLong) != c.cut || errors.Is(err, context.Canceled) != c.cut || int64(len(got)) > c.size || (!c.cut && int64(len(got)) != c.size) {
			t.Errorf("%+v: %d bytes, %v", c, len(got), err)
		}
	}
}

func TestADownloadFollowsNoRedirect(t *testing.T) {
	var reached atomic.Int64
	inside := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) { reached.Add(1) }))
	defer inside.Close()
	from := httptest.NewServer(http.RedirectHandler(inside.URL, http.StatusFound))
	defer from.Close()
	req, _ := http.NewRequestWithContext(
		context.WithValue(context.Background(), cappedKey{}, int64(10)), http.MethodGet, from.URL, nil)
	res, err := mediaClient(http.DefaultTransport).Do(req)
	if err != nil {
		t.Fatal(err)
	}
	_ = res.Body.Close()
	if res.StatusCode != http.StatusFound || reached.Load() != 0 {
		t.Errorf("status %d, and the other host got %d requests", res.StatusCode, reached.Load())
	}
}

// A delete during the request to the gateway leaves that request alone.
func TestADeleteDoesNotCutARequest(t *testing.T) {
	d := newDoor(t, 200)
	d.ask, d.voiceGate = []string{"3EB0TARGET"}, make(chan struct{})
	b := newBench(t, d.URL)
	b.device.download = gives("x")
	e := groupEvent(aNote())
	e.Info.ID = "3EB0TARGET"
	b.onEvent(e)
	eventually(t, "the request", func() bool { return len(d.spoke()) == 1 })
	d.says(func() { d.ask, d.gone = nil, []string{noteID} })
	b.onEvent(groupEvent(revoked()))
	time.Sleep(30 * time.Millisecond)
	if len(b.gateway.voice) != 1 {
		t.Error("the note gave its place away while the gateway works")
	}
	close(d.voiceGate)
	b.idle(t)
	if n := b.counts(); n.VoiceSent != 1 {
		t.Errorf("the counts are %+v", n)
	}
}

// TestMeasureTwoNotes gives the memory that a note of the full size and the
// largest small note need at one time:
//
//	go test -run TestMeasureTwoNotes -v . -args -measure
func TestMeasureTwoNotes(t *testing.T) {
	if !*measureMemory {
		t.Skip("give -args -measure to measure")
	}
	k := testKeys(t)
	from := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		_, _ = io.Copy(io.Discard, req.Body)
		signature := req.Header.Get("X-Metorite-Signature")
		env, _ := k.sealBody([]byte("{}"), answerText(200, signature))
		w.Header().Set("X-Metorite-Answer", k.signText(answerText(200, signature)))
		_, _ = w.Write(env)
	}))
	defer from.Close()
	b := newBench(t, from.URL)
	b.device.download = func(ctx context.Context, _ whatsmeow.DownloadableMessage) ([]byte, error) {
		// It grows as the read of whatsmeow does.
		return io.ReadAll(io.LimitReader(zeros{}, ctx.Value(cappedKey{}).(int64)-cipherExtra))
	}
	t.Logf("before: %s", measure())
	other := newBench(t, from.URL)
	other.gateway, other.device.download = b.gateway, b.device.download
	for i, id := range []string{"A", "B", "C", "D", "E", "F"} {
		size, each := uint64(maxVoiceBytes), b
		if i%2 == 1 {
			size, each = largeVoiceBytes, other
		}
		each.startNote(testGroup.String(), noteOf(id, aNote(func(a *waE2E.AudioMessage) { a.FileLength = &size })))
	}
	b.idle(t)
	other.idle(t)
	if n := b.counts(); n.VoiceSent+other.counts().VoiceSent != 6 {
		t.Errorf("the counts are %+v", n)
	}
	raw, _ := os.ReadFile("/proc/self/status")
	for _, line := range strings.Split(string(raw), "\n") {
		if strings.HasPrefix(line, "VmHWM") {
			t.Logf("the most at one time: %s", line)
		}
	}
}

type zeros struct{}

func (zeros) Read(p []byte) (int, error) { return len(p), nil }
