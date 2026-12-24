package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"slices"
	"strings"
	"testing"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types"
	"google.golang.org/protobuf/proto"
)

var (
	aPath   = proto.String("/v/secret-path")
	aKey    = bytes.Repeat([]byte{7}, 32)
	aHash   = bytes.Repeat([]byte{8}, 32)
	aCipher = bytes.Repeat([]byte{9}, 32)
)

// eachKind is one message of each kind of file, of the claimed size, with the
// kind of key that whatsmeow must open it with.
func eachKind(size uint64) map[string]struct {
	message *waE2E.Message
	media   whatsmeow.MediaType
} {
	n := proto.Uint64(size)
	video := func() *waE2E.VideoMessage {
		return &waE2E.VideoMessage{DirectPath: aPath, MediaKey: aKey, FileSHA256: aHash, FileEncSHA256: aCipher, FileLength: n}
	}
	return map[string]struct {
		message *waE2E.Message
		media   whatsmeow.MediaType
	}{
		"image": {&waE2E.Message{ImageMessage: &waE2E.ImageMessage{
			DirectPath: aPath, MediaKey: aKey, FileSHA256: aHash, FileEncSHA256: aCipher, FileLength: n}}, whatsmeow.MediaImage},
		"video": {&waE2E.Message{VideoMessage: video()}, whatsmeow.MediaVideo},
		"round": {&waE2E.Message{PtvMessage: video()}, whatsmeow.MediaVideo},
		"document": {&waE2E.Message{DocumentMessage: &waE2E.DocumentMessage{FileName: proto.String("Offer.pdf"),
			DirectPath: aPath, MediaKey: aKey, FileSHA256: aHash, FileEncSHA256: aCipher, FileLength: n}}, whatsmeow.MediaDocument},
		"song": {aNote(func(a *waE2E.AudioMessage) { a.PTT, a.FileLength = nil, n }), whatsmeow.MediaAudio},
	}
}

func (d *door) kept() []fileBody {
	d.mu.Lock()
	defer d.mu.Unlock()
	return slices.Clone(d.files)
}

func TestEachKindOfFileThatTheGatewayAsksForReachesIt(t *testing.T) {
	for name, c := range eachKind(9) {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			d.askFiles = []string{noteID}
			b := newBench(t, d.URL)
			var media whatsmeow.MediaType
			b.device.download = func(_ context.Context, m whatsmeow.DownloadableMessage) ([]byte, error) {
				media = whatsmeow.GetMediaType(m)
				return []byte("the bytes"), nil
			}
			if !b.onEvent(groupEvent(c.message)) {
				t.Fatal("the message was not acknowledged")
			}
			b.idle(t)
			got := d.kept()
			if len(got) != 1 || got[0].ID != noteID || got[0].GroupID != testGroup.String() ||
				got[0].Device != testOwnID || string(got[0].Data) != "the bytes" || got[0].TooLarge {
				t.Fatalf("the gateway got %+v", got)
			}
			if media != c.media {
				t.Errorf("the key is of the kind %q, not %q", media, c.media)
			}
			if n := b.counts(); n.FileSent != 1 || n.FileLost != 0 || n.VoiceSent != 0 || len(d.spoke()) != 0 {
				t.Errorf("the counts are %+v", n)
			}
			b.notesMu.Lock()
			defer b.notesMu.Unlock()
			if b.files != 0 {
				t.Errorf("%d files still hold a place", b.files)
			}
		})
	}
}

// With no request for this file, and for each message that must not leave
// WhatsApp, the service downloads nothing.
func TestNoOtherFileIsDownloaded(t *testing.T) {
	picture := func(change func(*waE2E.ImageMessage)) *waE2E.Message {
		m := eachKind(9)["image"].message
		change(m.GetImageMessage())
		return m
	}
	for name, c := range map[string]struct {
		files, voice []string
		message      *waE2E.Message
	}{
		"no request":                {nil, nil, picture(func(*waE2E.ImageMessage) {})},
		"a request for another id":  {[]string{"3EB0OTHER"}, nil, picture(func(*waE2E.ImageMessage) {})},
		"a request for a note":      {nil, []string{noteID}, picture(func(*waE2E.ImageMessage) {})},
		"a note asked for as file":  {[]string{noteID}, nil, aNote()},
		"a text":                    {[]string{noteID}, nil, textOf("hello")},
		"a sticker":                 {[]string{noteID}, nil, &waE2E.Message{StickerMessage: &waE2E.StickerMessage{DirectPath: aPath, MediaKey: aKey}}},
		"a view-once picture":       {[]string{noteID}, nil, picture(func(i *waE2E.ImageMessage) { i.ViewOnce = proto.Bool(true) })},
		"a picture with no key":     {[]string{noteID}, nil, picture(func(i *waE2E.ImageMessage) { i.MediaKey = nil })},
		"a picture with no path":    {[]string{noteID}, nil, picture(func(i *waE2E.ImageMessage) { i.DirectPath = nil })},
		"a picture with no hash":    {[]string{noteID}, nil, picture(func(i *waE2E.ImageMessage) { i.FileEncSHA256 = nil })},
		"a picture with a long key": {[]string{noteID}, nil, picture(func(i *waE2E.ImageMessage) { i.MediaKey = make([]byte, 1<<20) })},
		"a picture, a long path":    {[]string{noteID}, nil, picture(func(i *waE2E.ImageMessage) { i.DirectPath = proto.String("/" + strings.Repeat("a", maxPath)) })},
		"a picture that disappears": {[]string{noteID}, nil, picture(func(i *waE2E.ImageMessage) { i.ContextInfo = &waE2E.ContextInfo{Expiration: proto.Uint32(86400)} })},
		"a wrapped picture":         {[]string{noteID}, nil, &waE2E.Message{EphemeralMessage: wrapped(eachKind(9)["image"].message)}},
		"a picture, one hash twice": {[]string{noteID}, nil, picture(func(i *waE2E.ImageMessage) { i.FileEncSHA256 = i.FileSHA256 })},
	} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			d.askFiles, d.ask = c.files, c.voice
			b := newBench(t, d.URL)
			b.device.download = gives("the bytes")
			if !b.onEvent(groupEvent(c.message)) {
				t.Fatal("the message was not acknowledged")
			}
			b.idle(t)
			if b.device.did() != "" || len(d.kept()) != 0 || len(d.spoke()) != 0 {
				t.Errorf("the device did %q, and the gateway got %d files", b.device.did(), len(d.kept()))
			}
		})
	}
}

// A group with a timer, or one that asked for privacy, gives no file.
func TestAStoppedGroupGivesNoFile(t *testing.T) {
	for name, stop := range map[string]func(*bench){
		"a timer": func(b *bench) {
			b.device.groups = []*types.GroupInfo{{JID: testGroup, GroupEphemeral: types.GroupEphemeral{IsEphemeral: true}}}
		},
		"a stop": func(b *bench) {
			if !b.onEvent(privacyOn()) {
				t.Fatal("the stop was not kept")
			}
		},
	} {
		t.Run(name, func(t *testing.T) {
			d := newDoor(t, 200)
			d.askFiles = []string{noteID}
			b := newBench(t, d.URL)
			b.device.download = gives("the bytes")
			stop(b)
			b.onEvent(groupEvent(eachKind(9)["image"].message))
			b.idle(t)
			if b.device.did() != "" || len(d.kept()) != 0 {
				t.Errorf("the device did %q, and the gateway got %d files", b.device.did(), len(d.kept()))
			}
		})
	}
}

func TestAFileOverTheLimitSendsNoBytes(t *testing.T) {
	for name, c := range map[string]struct {
		claim uint64
		real  int
		did   bool
	}{
		"the claim":      {maxVoiceBytes + 1, 0, false},
		"the real bytes": {0, maxVoiceBytes + 1, true},
	} {
		for kind, k := range eachKind(c.claim) {
			t.Run(name+"/"+kind, func(t *testing.T) {
				d := newDoor(t, 200)
				d.askFiles = []string{noteID}
				b := newBench(t, d.URL)
				b.device.download = func(context.Context, whatsmeow.DownloadableMessage) ([]byte, error) {
					return make([]byte, c.real), nil
				}
				b.onEvent(groupEvent(k.message))
				b.idle(t)
				got := d.kept()
				if len(got) != 1 || !got[0].TooLarge || len(got[0].Data) != 0 || (b.device.did() != "") != c.did {
					t.Errorf("the device did %q, and the gateway got %d files", b.device.did(), len(got))
				}
			})
		}
	}
}

// The limit of a file is the one of its place, and a note keeps its claim.
func TestTheLimitOfAFileIsTheOneOfItsPlace(t *testing.T) {
	for claim, want := range map[uint64]int64{
		0: maxVoiceBytes, 9: largeVoiceBytes, largeVoiceBytes: largeVoiceBytes,
		largeVoiceBytes + 1: largeVoiceBytes + 1, maxVoiceBytes: maxVoiceBytes,
	} {
		if got := fileOf("A", eachKind(claim)["document"].message).limit(); got != want {
			t.Errorf("a claim of %d gives %d", claim, got)
		}
	}
	note := aNote(func(a *waE2E.AudioMessage) { a.FileLength = proto.Uint64(9) })
	if got := noteOf("A", note).limit(); got != 9 {
		t.Errorf("a note with a claim of 9 gives %d", got)
	}
}

// The body of a file is what the contract says, and it holds no key.
func TestTheBodyOfAFile(t *testing.T) {
	n := fileOf("A", eachKind(9)["document"].message)
	path, body := n.body("d", "g", []byte("x"), false)
	raw, err := json.Marshal(body)
	if err != nil || path != filePath || string(raw) != `{"device":"d","group_id":"g","id":"A","data":"eA=="}` {
		t.Errorf("%s got %s", path, raw)
	}
	_, body = n.body("d", "g", nil, true)
	if raw, _ = json.Marshal(body); string(raw) != `{"device":"d","group_id":"g","id":"A","too_large":true}` {
		t.Errorf("the body is %s", raw)
	}
	raw, err = json.Marshal(batch{Messages: []message{{ID: "A"}}, note: n})
	if err != nil || strings.Contains(string(raw), "secret-path") {
		t.Errorf("the ingest body is %s", raw)
	}
}

// An album fills the places of the files only. A note still gets its place.
func TestAnAlbumPushesNoNoteOut(t *testing.T) {
	d := newDoor(t, 200)
	b := newBench(t, d.URL)
	b.device.download = gives("x")
	for range voiceSlots {
		b.gateway.voice <- struct{}{}
	}
	picture := eachKind(9)["image"].message
	for i := range maxFiles + 3 {
		b.startNote(testGroup.String(), fileOf(strings.Repeat("A", i+1), picture))
	}
	b.startNote(testGroup.String(), noteOf("B", aNote()))
	if n := b.counts(); n.FileLost != 3 || n.LastFileError != "queue_full" || n.VoiceLost != 0 {
		t.Errorf("the counts are %+v", n)
	}
	for range voiceSlots {
		<-b.gateway.voice
	}
	b.idle(t)
	if n := b.counts(); n.FileSent != maxFiles || n.VoiceSent != 1 || len(d.kept()) != maxFiles {
		t.Errorf("the counts are %+v", n)
	}
}

// TestMeasureTwoFiles gives the memory that a file of the full size and the
// largest small file need at one time. Run each kind in its own process,
// because the kernel keeps one highest number for each process:
//
//	go test -run 'TestMeasureTwoFiles/image' -v . -args -measure
func TestMeasureTwoFiles(t *testing.T) {
	if !*measureMemory {
		t.Skip("give -args -measure to measure")
	}
	for name := range eachKind(1) {
		t.Run(name, func(t *testing.T) {
			k := testKeys(t)
			from := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
				_, _ = io.Copy(io.Discard, req.Body)
				signature := req.Header.Get("X-Metorite-Signature")
				env, _ := k.sealBody([]byte("{}"), answerText(200, signature))
				w.Header().Set("X-Metorite-Answer", k.signText(answerText(200, signature)))
				_, _ = w.Write(env)
			}))
			defer from.Close()
			b, other := newBench(t, from.URL), newBench(t, from.URL)
			b.device.download = func(ctx context.Context, _ whatsmeow.DownloadableMessage) ([]byte, error) {
				// It grows as the read of whatsmeow does.
				return io.ReadAll(io.LimitReader(zeros{}, ctx.Value(cappedKey{}).(int64)-cipherExtra))
			}
			other.gateway, other.device.download = b.gateway, b.device.download
			for i, id := range []string{"A", "B", "C", "D", "E", "F"} {
				size, each := uint64(maxVoiceBytes), b
				if i%2 == 1 {
					size, each = largeVoiceBytes, other
				}
				each.startNote(testGroup.String(), fileOf(id, eachKind(size)[name].message))
			}
			b.idle(t)
			other.idle(t)
			if n := b.counts().FileSent + other.counts().FileSent; n != 6 {
				t.Errorf("%d files passed", n)
			}
			raw, _ := os.ReadFile("/proc/self/status")
			for _, line := range strings.Split(string(raw), "\n") {
				if strings.HasPrefix(line, "VmHWM") {
					t.Logf("the most at one time: %s", line)
				}
			}
		})
	}
}
