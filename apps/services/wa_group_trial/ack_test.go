package main

import (
	"context"
	"log"
	"path/filepath"
	"strings"
	"testing"

	"go.mau.fi/libsignal/groups"
	"go.mau.fi/libsignal/protocol"
	"go.mau.fi/whatsmeow"
	waBinary "go.mau.fi/whatsmeow/binary"
	"go.mau.fi/whatsmeow/store"
	"google.golang.org/protobuf/proto"
)

// This is the proof that whatsmeow itself holds back the acknowledgement. A
// member sends one encrypted group message. The real client decrypts it, with
// the settings of newLinkedDevice and the real encrypted store.
//
// The client has no socket, so each acknowledgement fails with a warning. The
// warning is the trace of the acknowledgement.
func TestWhatsmeowHoldsBackTheAcknowledgement(t *testing.T) {
	const tried = "Failed to send"
	ctx := context.Background()
	d := newDoor(t, 500)
	b := newBench(t, d.URL)
	b.stay()

	ours := testDevice(t, b.store, "919800000001", "111000111000111")
	theirs := testDevice(t, testStore(t, filepath.Join(t.TempDir(), storeFile), otherKey), testPhone.User, testLID.User)
	client := newLinkedDevice(ours, quietLog{log.New(b.out, "", 0)}, b.onEvent).(*whatsmeow.Client)

	// The member gives the key of the group to our device, and then writes.
	name := protocol.NewSenderKeyName(testGroup.String(), testLID.SignalAddress())
	theirBuilder := groups.NewGroupSessionBuilder(theirs, store.SignalProtobufSerializer)
	key, err := theirBuilder.Create(ctx, name)
	if err != nil {
		t.Fatal(err)
	}
	client.DangerousInternals().HandleSenderKeyDistributionMessage(ctx, testGroup, testLID, key.Serialize())
	plain, err := proto.Marshal(textOf("CANARY-group-text"))
	if err != nil {
		t.Fatal(err)
	}
	plain = append(plain, 1) // the padding of one byte
	encrypted, err := groups.NewGroupCipher(theirBuilder, name, theirs).Encrypt(ctx, plain)
	if err != nil {
		t.Fatal(err)
	}
	arrive := func() {
		client.DangerousInternals().HandleEncryptedMessage(ctx, &waBinary.Node{
			Tag: "message",
			Attrs: waBinary.Attrs{
				"from": testGroup, "participant": testLID, "participant_pn": testPhone, "addressing_mode": "lid",
				"id": "3EB0000001", "t": "1765432100", "type": "text", "notify": "CANARY-name",
			},
			Content: []waBinary.Node{{
				Tag: "enc", Attrs: waBinary.Attrs{"type": "skmsg", "v": "2"}, Content: encrypted.SignedSerialize(),
			}},
		})
	}

	arrive()
	if len(d.got()) != 1 || strings.Contains(b.out.String(), tried) {
		t.Fatalf("the gateway failed, and whatsmeow acknowledged the message (%d requests):\n%s", len(d.got()), b.out)
	}
	if !strings.Contains(b.out.String(), "Handler for <x> failed") {
		t.Fatalf("whatsmeow did not see the failure:\n%s", b.out)
	}

	// WhatsApp sends it again after the next connect. The key of the message is
	// used up, so the text now comes from the encrypted store.
	d.answer.Store(200)
	b.relay.mu.Lock()
	b.relay.holding = false
	b.relay.mu.Unlock()
	arrive()
	got := d.got()
	if len(got) != 2 || got[1].Messages[0].Body != "CANARY-group-text" || got[1].Messages[0].SenderPhone != testPhone.User {
		t.Fatalf("the gateway got %+v\n%s", got, b.out)
	}
	if !strings.Contains(b.out.String(), tried) {
		t.Fatalf("the gateway took the message, and whatsmeow did not acknowledge it:\n%s", b.out)
	}

	// A third time is only acknowledged: the gateway has it.
	arrive()
	if len(d.got()) != 2 {
		t.Error("the gateway got the message once more")
	}
	for _, secret := range []string{"CANARY", testLID.User, testPhone.User, testGroup.User} {
		if strings.Contains(b.out.String(), secret) {
			t.Errorf("the log holds %q:\n%s", secret, b.out)
		}
	}
}

func TestTheClientListens(t *testing.T) {
	s := testStore(t, filepath.Join(t.TempDir(), storeFile), testKey)
	device := testDevice(t, s, "919800000001", "111000111000111")
	c := newLinkedDevice(device, quietLog{log.New(&syncBuffer{}, "", 0)}, func(any) bool { return true }).(*whatsmeow.Client)
	if !c.SynchronousAck || !c.EnableDecryptedEventBuffer {
		t.Error("whatsmeow acknowledges a message before the gateway has it")
	}
	if c.AutomaticMessageRerequestFromPhone {
		t.Error("whatsmeow sends a request to the phone by itself")
	}
	if !c.ManualHistorySyncDownload || store.DeviceProps.GetRequireFullSync() {
		t.Error("whatsmeow reads the old messages")
	}
	if store.DeviceProps.GetOs() != "Metorite" {
		t.Errorf("the phone shows %q", store.DeviceProps.GetOs())
	}
}
