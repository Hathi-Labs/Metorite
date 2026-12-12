package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"time"

	"github.com/skip2/go-qrcode"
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
// here sends a message, a read receipt or a presence, or joins a group.
// listen_test.go pins this list.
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
	GetJoinedGroups(ctx context.Context) ([]*types.GroupInfo, error)
	DecryptSecretEncryptedMessage(ctx context.Context, e *events.Message) (*waE2E.Message, error)
}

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

// leaveForRun is the handler of `pair` and of `groups`. They connect, and only
// `run` may take a group message. So the message is not acknowledged here.
func leaveForRun(connected chan<- struct{}) func(any) bool {
	return func(evt any) bool {
		switch e := evt.(type) {
		case *events.Connected:
			select {
			case connected <- struct{}{}:
			default:
			}
		case *events.Message:
			return e.Info.Chat.Server != types.GroupServer
		}
		return true
	}
}

// handOver is the time that the phone takes to give its keys after a pairing.
var handOver = 10 * time.Second

// pair shows a QR code. The owner scans it with the phone of the company SIM.
func pair(ctx context.Context, device linkedDevice, connected <-chan struct{}, screen io.Writer) error {
	codes, err := device.GetQRChannel(ctx)
	if err != nil {
		return errors.New("the pairing did not start")
	}
	if err := device.Connect(); err != nil {
		return errors.New("WhatsApp did not answer")
	}
	defer device.Disconnect()
	for item := range codes {
		switch item.Event {
		case whatsmeow.QRChannelEventCode:
			qr, err := qrcode.New(item.Code, qrcode.Low)
			if err != nil {
				return errors.New("the QR code is not readable")
			}
			fmt.Fprintf(screen, "%s\nOn the phone: Linked devices, Link a device. This code lasts %s.\n",
				qr.ToSmallString(false), item.Timeout)
		case whatsmeow.QRChannelSuccess.Event:
			if !waitFor(ctx, connected, time.Minute) {
				return errors.New("paired, but the first connection did not come. Run `groups` to try it")
			}
			waitFor(ctx, nil, handOver)
			fmt.Fprintln(screen, "Paired.")
			return nil
		default:
			return errors.New("the pairing ended: " + item.Event)
		}
	}
	return errors.New("the pairing ended")
}

// listGroups writes the groups of this number on the screen, and nowhere else.
func listGroups(ctx context.Context, device linkedDevice, stopped map[string]bool,
	connected <-chan struct{}, screen io.Writer) error {
	if err := device.Connect(); err != nil {
		return errors.New("WhatsApp did not answer")
	}
	defer device.Disconnect()
	if !waitFor(ctx, connected, time.Minute) {
		return errors.New("no connection in one minute")
	}
	all, err := device.GetJoinedGroups(ctx)
	if err != nil {
		return errors.New("WhatsApp did not list the groups")
	}
	for _, g := range all {
		note := ""
		switch {
		case stopped[g.JID.String()]:
			note = "  (not read: Advanced Chat Privacy)"
		case g.IsEphemeral:
			note = "  (not read: disappearing messages)"
		}
		fmt.Fprintf(screen, "%s  %s%s\n", g.JID, g.Name, note)
	}
	return nil
}

func waitFor(ctx context.Context, ch <-chan struct{}, most time.Duration) bool {
	select {
	case <-ch:
		return true
	case <-ctx.Done():
	case <-time.After(most):
	}
	return false
}
