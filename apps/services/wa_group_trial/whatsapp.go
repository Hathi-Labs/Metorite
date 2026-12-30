package main

import (
	"context"
	"io"
	"net/http"
	"time"

	"go.mau.fi/whatsmeow"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/store"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"
)

// linkedDevice is every call that this service makes on the whatsmeow client,
// and no other file imports that client. The service listens, so no method
// here sends a read receipt or a presence, or joins a group. The pairing
// (GetQRChannel and Connect), the logout and SendMessage are its only acts that
// change a state at WhatsApp. listen_test.go pins this list.
//
// SendMessage has TWO callers. postAnswer posts the answer of Mira to a message
// that tagged her, and send.go holds the rules before it. postDirect sends one
// direct message to a linked member (WN-10), and direct.go holds the rules.
//
// Download gets one voice note or file that the gateway asked for (voice.go).
// It asks WhatsApp for a file, and no other person sees that.
//
// The one exception is the protocol itself, which whatsmeow runs without a call
// from us. It pairs, keeps the connection alive, uploads its keys, acknowledges
// a message, and sends the delivery receipt "inactive" (no grey ticks). It asks
// a sender again for a message that did not decrypt, and it exchanges keys and
// receipts with its own phone.
type linkedDevice interface {
	GetQRChannel(ctx context.Context) (<-chan whatsmeow.QRChannelItem, error)
	Connect() error
	Disconnect()
	Logout(ctx context.Context) error
	GetJoinedGroups(ctx context.Context) ([]*types.GroupInfo, error)
	DecryptSecretEncryptedMessage(ctx context.Context, e *events.Message) (*waE2E.Message, error)
	Download(ctx context.Context, file whatsmeow.DownloadableMessage) ([]byte, error)
	SendMessage(ctx context.Context, to types.JID, m *waE2E.Message, extra ...whatsmeow.SendRequestExtra) (whatsmeow.SendResponse, error)
}

// postAnswer posts plain text that quotes one message of the group. It names
// nobody: the list of the mentions is empty, and "@all" in the text is only text.
// LIVE: only a real group shows how a phone draws a quote with no copy of the
// message.
func postAnswer(ctx context.Context, device linkedDevice, a answerAsk, sender types.JID) (time.Time, types.JID, error) {
	wait := answerWait
	if end, ok := ctx.Deadline(); ok {
		wait = max(time.Until(end), time.Millisecond)
	}
	res, err := device.SendMessage(ctx, a.group, &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{
		Text: proto.String(a.Text),
		ContextInfo: &waE2E.ContextInfo{
			StanzaID:    proto.String(a.To),
			Participant: proto.String(sender.ToNonAD().String()),
		},
	}}, whatsmeow.SendRequestExtra{ID: a.ID, Timeout: wait})
	return res.Timestamp, res.Sender, err
}

// postDirect sends plain text to one linked member. The address is the one that
// the member wrote from. It quotes nothing and names nobody.
func postDirect(ctx context.Context, device linkedDevice, to types.JID, d directAsk) (time.Time, error) {
	wait := answerWait
	if end, ok := ctx.Deadline(); ok {
		wait = max(time.Until(end), time.Millisecond)
	}
	res, err := device.SendMessage(ctx, to, &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{
		Text: proto.String(d.Text),
	}}, whatsmeow.SendRequestExtra{ID: d.ID, Timeout: wait})
	return res.Timestamp, err
}

// newClient makes the client of one device. A test gives a fake one.
type newClient func(device *store.Device, log waLog.Logger, onEvent func(any) bool) linkedDevice

func newLinkedDevice(device *store.Device, log waLog.Logger, onEvent func(any) bool) linkedDevice {
	store.DeviceProps.Os = proto.String("Metorite") // the name in "Linked devices"
	client := whatsmeow.NewClient(device, log)
	// No acknowledgement before onEvent answers true. WhatsApp then sends the
	// message again after the next connect. Its key works once, so whatsmeow
	// keeps the plain text in our encrypted store until then.
	client.SynchronousAck = true
	client.EnableDecryptedEventBuffer = true
	// The network may be away at the start. whatsmeow then tries again, with a
	// growing pause.
	client.InitialAutoReconnect = true
	// The old messages stay on the phone.
	client.ManualHistorySyncDownload = true
	client.SetMediaHTTPClient(mediaClient(http.DefaultTransport))
	client.AddEventHandlerWithSuccessStatus(onEvent)
	return client
}

// mediaClient is the client that whatsmeow gets each file with.
func mediaClient(next http.RoundTripper) *http.Client {
	return &http.Client{Transport: cappedMedia{next}, CheckRedirect: func(req *http.Request, via []*http.Request) error {
		// The hosts come from WhatsApp. A redirect could name any other one.
		if _, ours := req.Context().Value(cappedKey{}).(int64); ours || len(via) >= 10 {
			return http.ErrUseLastResponse
		}
		return nil
	}}
}

// cappedMedia puts a limit on the bytes of a voice note or a file. whatsmeow reads a file
// whole before it checks its size. whatsmeow gets its own files through the
// same client, so the limit binds only a request whose context holds one.
type cappedMedia struct{ next http.RoundTripper }

type cappedKey struct{}

func (c cappedMedia) RoundTrip(req *http.Request) (*http.Response, error) {
	res, err := c.next.RoundTrip(req)
	if limit, ok := req.Context().Value(cappedKey{}).(int64); ok && err == nil {
		res.Body = &cappedBody{ReadCloser: res.Body, left: limit, over: res.ContentLength > limit}
	}
	return res, err
}

// cappedBody gives errTooLong from a read. An error of RoundTrip would look
// like a fault of the network, and whatsmeow would then try five times.
type cappedBody struct {
	io.ReadCloser
	left int64
	over bool
}

func (b *cappedBody) Read(p []byte) (int, error) {
	if b.over || b.left < 0 {
		return 0, errTooLong
	}
	n, err := b.ReadCloser.Read(p[:min(int64(len(p)), b.left+1)])
	if b.left -= int64(n); b.left < 0 {
		return 0, errTooLong
	}
	return n, err
}

// qrStep is one step of a pairing: a new code, or the end. A code lives in
// memory only. No log and no file gets it.
type qrStep struct {
	code  string
	lasts time.Duration
	end   string // "", "success", "timeout" or another short code of whatsmeow
}

const pairSuccess = "success"

// startPairing asks whatsmeow for the codes of a new device. Connect starts
// them. The steps end with the context.
func startPairing(ctx context.Context, device linkedDevice) (<-chan qrStep, error) {
	items, err := device.GetQRChannel(ctx)
	if err != nil {
		return nil, err
	}
	out := make(chan qrStep, 1)
	go func() {
		defer close(out)
		for item := range items {
			step := qrStep{end: item.Event}
			switch item.Event {
			case whatsmeow.QRChannelEventCode:
				step = qrStep{code: item.Code, lasts: item.Timeout}
			case whatsmeow.QRChannelSuccess.Event:
				step.end = pairSuccess
			}
			select {
			case out <- step:
			case <-ctx.Done():
				return
			}
			if step.end != "" {
				return
			}
		}
	}()
	return out, nil
}
