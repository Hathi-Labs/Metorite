package main

import (
	"context"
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
// here sends a message, a read receipt or a presence, or joins a group. The
// pairing (GetQRChannel and Connect) and the logout are its only acts that
// change a state at WhatsApp. listen_test.go pins this list.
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
	client.AddEventHandlerWithSuccessStatus(onEvent)
	return client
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
