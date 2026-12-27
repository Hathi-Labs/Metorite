package main

import (
	"context"
	"errors"
	"fmt"
	"slices"
	"time"

	"go.mau.fi/whatsmeow/proto/waE2E"
	"google.golang.org/protobuf/proto"
)

// The service downloads a voice note or a file that the gateway asked for by
// its id (project-docs/specs/team_chats.md sections 7.11 and 7.15). With no such
// answer it downloads nothing. The bytes live in memory only. No log, no file
// and no error text of a download leaves this process. files.go holds what is
// different for a photo, a video, an audio file and a document.
const (
	maxVoiceBytes   = 16 << 20 // of one note or one file
	maxVoiceSeconds = 600
	// WhatsApp adds a MAC and the padding of the cipher to a file.
	cipherExtra = 1024
	// A larger note runs alone among the larger ones. TestMeasureTwoNotes gave
	// 430 MiB for two notes of 16 MB, and the unit stops at 512 MiB with every
	// device of every org.
	largeVoiceBytes = 4 << 20
	// voiceSlots is the notes and the files that this process works on at one
	// time, over all its devices. The gateway takes two (section 7.11 item 3).
	voiceSlots = 2
	// maxNotes is the notes of one device that may wait or run. One more gets
	// no fetch, and its message stays a label.
	maxNotes      = 50
	fetchDeadline = 2 * time.Minute
)

// errTooLong says that a download has more bytes than a note may have. It is a
// context.Canceled too, because whatsmeow then asks no other host for the file.
var errTooLong = fmt.Errorf("the file is too long: %w", context.Canceled)

// voiceNote is what a download needs. It travels beside the message, in an
// unexported field of the batch, so no JSON and no log can hold the key.
// A file travels the same way, with voice false.
type voiceNote struct {
	id      string
	voice   bool
	seconds uint32 // the claim of the sender, for a note only
	file    mediaFile
}

// voiceBody is the plain body of a voice request
// (contract/v2/voice.schema.json).
type voiceBody struct {
	Device  string `json:"device"`
	GroupID string `json:"group_id"`
	ID      string `json:"id"`
	Audio   []byte `json:"audio,omitempty"` // base64 in JSON
	TooLong bool   `json:"too_long,omitempty"`
}

// noteOf keeps the few fields that a download needs. The rest of the message,
// such as the quoted text, does not wait in memory with it.
func noteOf(id string, m *waE2E.Message) *voiceNote {
	a := m.GetAudioMessage()
	if a == nil {
		return nil
	}
	return &voiceNote{id: id, voice: true, seconds: a.GetSeconds(), file: audioOf(a)}
}

func audioOf(a *waE2E.AudioMessage) *waE2E.AudioMessage {
	return &waE2E.AudioMessage{
		DirectPath: proto.String(a.GetDirectPath()), MediaKey: a.GetMediaKey(),
		FileSHA256: a.GetFileSHA256(), FileEncSHA256: a.GetFileEncSHA256(),
		FileLength: proto.Uint64(a.GetFileLength()),
	}
}

// tooLong reads the claims of the sender. The real bytes are counted too.
func (n *voiceNote) tooLong() bool {
	return n.seconds > maxVoiceSeconds || n.file.GetFileLength() > maxVoiceBytes
}

// limit is the most bytes that a download may give: the claim of the sender,
// or 16 MB when there is no claim. So a wrong claim cannot use more memory.
// A file with a small claim may use all of the small place, because a false
// "too large" stays with its message for good.
func (n *voiceNote) limit() int64 {
	if claim := int64(n.file.GetFileLength()); claim > 0 && claim <= maxVoiceBytes {
		if !n.voice {
			return max(claim, largeVoiceBytes)
		}
		return claim
	}
	return maxVoiceBytes
}

// sealed says whether the file has its key and both of its hashes. whatsmeow
// takes a file with no hash of the cipher text for a plain file, and then
// checks no key. A real voice note always has all three.
func (n *voiceNote) sealed() bool {
	return n.file.GetDirectPath() != "" && len(n.file.GetMediaKey()) == 32 &&
		len(n.file.GetFileSHA256()) == 32 && len(n.file.GetFileEncSHA256()) == 32 &&
		!slices.Equal(n.file.GetFileSHA256(), n.file.GetFileEncSHA256())
}

// onAnswer acts on the answer to one batch. It starts the fetch of the note
// that this batch holds, and only when the gateway asked for it. A delete that
// the gateway took ends the fetch of its target. The gateway decides who may
// delete, so a refused delete ends nothing.
func (r *relay) onAnswer(b batch, a stored) {
	for _, m := range b.Messages {
		if m.Op == "delete" && slices.Contains(a.Stored, m.ID) {
			r.dropNote(b.GroupID, m.TargetID)
		}
	}
	if b.note != nil && slices.Contains(b.note.asked(a), b.note.id) {
		r.startNote(b.GroupID, b.note)
	}
}

func noteKey(group, id string) string { return group + "\n" + id }

// startNote never waits, so it never holds the line of the device.
func (r *relay) startNote(group string, n *voiceNote) {
	key := noteKey(group, n.id)
	r.notesMu.Lock()
	defer r.notesMu.Unlock()
	if r.notes[key] != nil {
		return // WhatsApp sent the message again while the note runs
	}
	// Each kind has its own places, so an album never pushes a note out.
	most, wait := maxNotes, len(r.notes)-r.files
	if !n.voice {
		most, wait = maxFiles, r.files
	}
	if !n.voice && !n.small() {
		r.state.fetched(n.voice, "no_key")
		return
	}
	if wait >= most {
		r.state.fetched(n.voice, "queue_full")
		return
	}
	ctx, cancel := context.WithCancel(r.ctx)
	if r.notes == nil {
		r.notes, r.turn = map[string]context.CancelFunc{}, make(chan struct{}, 1)
	}
	r.notes[key] = cancel
	if !n.voice {
		r.files++
	}
	go safely(r.log, func() {
		defer func() {
			cancel()
			r.notesMu.Lock()
			delete(r.notes, key)
			if !n.voice {
				r.files--
			}
			r.notesMu.Unlock()
		}()
		code := r.passNote(ctx, group, n)
		if r.ctx.Err() == nil {
			// Else the device ended, and a new pairing may own the state file.
			r.state.fetched(n.voice, code)
		}
	})
}

func (r *relay) dropNote(group, id string) {
	r.notesMu.Lock()
	defer r.notesMu.Unlock()
	if cancel := r.notes[noteKey(group, id)]; cancel != nil {
		cancel()
	}
}

// passNote takes one note from WhatsApp to the gateway. It gives a short code
// when the note did not pass. There is no second try: the message stays a
// label, and a wrong note never holds another one.
func (r *relay) passNote(ctx context.Context, group string, n *voiceNote) string {
	// One device runs one note at a time. So a member who sends fifty notes
	// holds up the notes of that org only, and never the ones of another org.
	select {
	case r.turn <- struct{}{}:
		defer func() { <-r.turn }()
	case <-ctx.Done():
		return "cancelled"
	}
	// A hold gives its messages to the gateway while the device is away from
	// WhatsApp, and a download needs the connection. The wait takes no place of
	// another org.
	if back := r.afterHold(); back != nil {
		select {
		case <-back:
		case <-ctx.Done():
			return "cancelled"
		}
	}
	places := []chan struct{}{r.gateway.voice}
	if !n.tooLong() && n.limit() > largeVoiceBytes {
		places = []chan struct{}{r.gateway.large, r.gateway.voice}
	}
	for _, place := range places {
		select {
		case place <- struct{}{}:
			defer func() { <-place }()
		case <-ctx.Done():
			return "cancelled"
		}
	}
	if ctx.Err() != nil {
		return "cancelled"
	}
	// The group may have asked for privacy while the note waited.
	if r.isStopped(group) {
		return "group_stopped"
	}
	var data []byte
	tooLong := n.tooLong()
	if !tooLong {
		if !n.sealed() {
			return "no_key"
		}
		var err error
		data, err = r.fetch(ctx, n)
		switch {
		case ctx.Err() != nil:
			return "cancelled"
		case errors.Is(err, errTooLong) || len(data) > maxVoiceBytes:
			tooLong, data = true, nil
		case err != nil || len(data) == 0:
			return "download"
		}
		if r.isStopped(group) {
			return "group_stopped"
		}
	}
	if ctx.Err() != nil {
		return "cancelled"
	}
	// A delete does not end this request, and the end of the device does not end
	// it. The gateway keeps its place until the work ends, so the next note, also
	// one of another org, would find no place. The gateway itself keeps the words
	// of a deleted note and of an ended link out.
	path, body := n.body(r.deviceJID(), group, data, tooLong)
	answer, code := r.gateway.sendMedia(context.WithoutCancel(r.ctx), r.org, path, body)
	if answer == notWanted {
		return "not_wanted"
	}
	return code
}

func (r *relay) fetch(ctx context.Context, n *voiceNote) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, fetchDeadline)
	defer cancel()
	return r.device.Download(context.WithValue(ctx, cappedKey{}, n.limit()+cipherExtra), n.file)
}
