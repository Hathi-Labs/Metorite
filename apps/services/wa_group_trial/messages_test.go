package main

import (
	"strings"
	"testing"
	"time"

	"go.mau.fi/whatsmeow/proto/waCommon"
	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
	"google.golang.org/protobuf/proto"
)

var (
	testGroup = types.NewJID("120363000000000001", types.GroupServer)
	testLID   = types.NewJID("777000111222333", types.HiddenUserServer)
	testPhone = types.NewJID("919800000002", types.DefaultUserServer)
	india     = time.FixedZone("IST", 5*3600+1800)
)

// groupEvent is a message of another person in a group, as whatsmeow gives it.
func groupEvent(m *waE2E.Message) *events.Message {
	e := &events.Message{RawMessage: m, Info: types.MessageInfo{
		MessageSource: types.MessageSource{Chat: testGroup, Sender: testLID, SenderAlt: testPhone, IsGroup: true},
		ID:            "3EB0000001", PushName: "Asha", Timestamp: time.Date(2026, 12, 10, 18, 30, 0, 0, india),
	}}
	return e.UnwrapRaw()
}

func wrapped(m *waE2E.Message) *waE2E.FutureProofMessage {
	return &waE2E.FutureProofMessage{Message: m}
}

func textOf(s string) *waE2E.Message { return &waE2E.Message{Conversation: proto.String(s)} }

func edited(m *waE2E.Message) *waE2E.Message {
	return &waE2E.Message{EditedMessage: wrapped(&waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{
		Type:          waE2E.ProtocolMessage_MESSAGE_EDIT.Enum(),
		Key:           &waCommon.MessageKey{ID: proto.String("3EB0TARGET")},
		EditedMessage: m,
	}})}
}

func revoked() *waE2E.Message {
	return &waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{
		Type: waE2E.ProtocolMessage_REVOKE.Enum(),
		Key:  &waCommon.MessageKey{ID: proto.String("3EB0TARGET")},
	}}
}

func poll(name string) *waE2E.PollCreationMessage {
	return &waE2E.PollCreationMessage{Name: proto.String(name)}
}

func TestWhatTheTrialKeeps(t *testing.T) {
	reply := &waE2E.ContextInfo{
		StanzaID:      proto.String("3EB0QUOTED"),
		QuotedMessage: textOf("the quoted text stays here"),
	}
	base := message{
		ID: "3EB0000001", Op: "new", SentAt: "2026-12-10T13:00:00Z", Kind: "text",
		SenderID: "777000111222333@lid", SenderPhone: "919800000002", SenderName: "Asha",
	}
	with := func(change func(*message)) message {
		m := base
		change(&m)
		return m
	}
	for name, c := range map[string]struct {
		in   *waE2E.Message
		want message
	}{
		"a text": {textOf("The truck is late"), with(func(m *message) { m.Body = "The truck is late" })},
		"a reply": {
			&waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{Text: proto.String("Yes"), ContextInfo: reply}},
			with(func(m *message) { m.Body, m.ReplyToID = "Yes", "3EB0QUOTED" }),
		},
		"a reply to a status": {
			&waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{Text: proto.String("Nice"), ContextInfo: &waE2E.ContextInfo{
				StanzaID: proto.String("3EB0STATUS"), RemoteJID: proto.String("status@broadcast")}}},
			with(func(m *message) { m.Body = "Nice" }),
		},
		"an image": {
			&waE2E.Message{ImageMessage: &waE2E.ImageMessage{Caption: proto.String("The invoice"), ContextInfo: reply}},
			with(func(m *message) { m.Kind, m.Body, m.ReplyToID = "media", "The invoice", "3EB0QUOTED" }),
		},
		"a video": {
			&waE2E.Message{VideoMessage: &waE2E.VideoMessage{Caption: proto.String("The noise")}},
			with(func(m *message) { m.Kind, m.Body = "media", "The noise" }),
		},
		"a video note": {&waE2E.Message{PtvMessage: &waE2E.VideoMessage{}}, with(func(m *message) { m.Kind = "media" })},
		"a file": {
			&waE2E.Message{DocumentWithCaptionMessage: wrapped(&waE2E.Message{DocumentMessage: &waE2E.DocumentMessage{
				Caption: proto.String("Read this"), FileName: proto.String("quote.pdf")}})},
			with(func(m *message) { m.Kind, m.Body, m.MediaName = "media", "Read this", "quote.pdf" }),
		},
		"a voice note":  {&waE2E.Message{AudioMessage: &waE2E.AudioMessage{PTT: proto.Bool(true)}}, with(func(m *message) { m.Kind = "voice" })},
		"an audio file": {&waE2E.Message{AudioMessage: &waE2E.AudioMessage{}}, with(func(m *message) { m.Kind = "media" })},
		"a poll":        {&waE2E.Message{PollCreationMessage: poll("Lunch?")}, with(func(m *message) { m.Body = "Lunch?" })},
		"a poll V2":     {&waE2E.Message{PollCreationMessageV2: poll("Lunch?")}, with(func(m *message) { m.Body = "Lunch?" })},
		"a poll V3":     {&waE2E.Message{PollCreationMessageV3: poll("Lunch?")}, with(func(m *message) { m.Body = "Lunch?" })},
		"a poll V4": {
			&waE2E.Message{PollCreationMessageV4: wrapped(&waE2E.Message{PollCreationMessage: poll("Lunch?")})},
			with(func(m *message) { m.Body = "Lunch?" }),
		},
		"an edit": {edited(textOf("The truck is here")), with(func(m *message) {
			m.Op, m.TargetID, m.Body = "edit", "3EB0TARGET", "The truck is here"
		})},
		"an edit of a caption": {
			edited(&waE2E.Message{ImageMessage: &waE2E.ImageMessage{Caption: proto.String("The right invoice")}}),
			with(func(m *message) {
				m.Op, m.TargetID, m.Kind, m.Body = "edit", "3EB0TARGET", "media", "The right invoice"
			}),
		},
		"a delete": {revoked(), with(func(m *message) { m.Op, m.TargetID, m.Kind = "delete", "3EB0TARGET", "system" })},
	} {
		t.Run(name, func(t *testing.T) {
			got, reason := readMessage(groupEvent(c.in))
			if reason != keep || got != c.want {
				t.Errorf("reason %q\n got %+v\nwant %+v", reason, got, c.want)
			}
		})
	}

	// The attribute of the stanza is no proof of an admin. relay.go asks the
	// list of the group (TestByAdminComesFromTheListOfTheGroup).
	t.Run("a delete that claims an admin", func(t *testing.T) {
		e := groupEvent(revoked())
		e.Info.Edit = types.EditAttributeAdminRevoke
		if got, reason := readMessage(e); reason != keep || got.Op != "delete" || got.ByAdmin {
			t.Errorf("reason %q, got %+v", reason, got)
		}
	})
}

func TestWhatTheTrialDrops(t *testing.T) {
	in := func(chat types.JID) func(*events.Message) {
		return func(e *events.Message) { e.Info.Chat = chat }
	}
	about := func(c *waE2E.ContextInfo) *waE2E.Message {
		return &waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{Text: proto.String("hello"), ContextInfo: c}}
	}
	limited := &waCommon.LimitSharing{SharingLimited: proto.Bool(true)}
	image := &waE2E.Message{ImageMessage: &waE2E.ImageMessage{}}
	for name, c := range map[string]struct {
		in     *waE2E.Message
		change func(*events.Message)
		want   drop
	}{
		"a 1:1 chat":         {textOf("hello"), in(testPhone), dropDirect},
		"a 1:1 chat by LID":  {textOf("hello"), in(testLID), dropDirect},
		"a status":           {textOf("hello"), in(types.StatusBroadcastJID), dropStatus}, // IsGroup is true here
		"a broadcast list":   {textOf("hello"), in(types.NewJID("123", types.BroadcastServer)), dropStatus},
		"a channel":          {textOf("hello"), in(types.NewJID("123", types.NewsletterServer)), dropChannel},
		"our own message":    {textOf("hello"), func(e *events.Message) { e.Info.IsFromMe = true }, dropOwn},
		"a group status":     {about(&waE2E.ContextInfo{IsGroupStatus: proto.Bool(true)}), nil, dropStatus},
		"a reaction":         {&waE2E.Message{ReactionMessage: &waE2E.ReactionMessage{Text: proto.String("ok")}}, nil, dropReaction},
		"a secret reaction":  {&waE2E.Message{EncReactionMessage: &waE2E.EncReactionMessage{}}, nil, dropReaction},
		"a vote":             {&waE2E.Message{PollUpdateMessage: &waE2E.PollUpdateMessage{}}, nil, dropVote},
		"a view-once":        {&waE2E.Message{ViewOnceMessage: wrapped(image)}, nil, dropViewOnce},
		"a view-once V2":     {&waE2E.Message{ViewOnceMessageV2: wrapped(image)}, nil, dropViewOnce},
		"a view-once voice":  {&waE2E.Message{ViewOnceMessageV2Extension: wrapped(&waE2E.Message{AudioMessage: &waE2E.AudioMessage{}})}, nil, dropViewOnce},
		"a view-once field":  {&waE2E.Message{ImageMessage: &waE2E.ImageMessage{ViewOnce: proto.Bool(true)}}, nil, dropViewOnce},
		"a timer (wrapped)":  {&waE2E.Message{EphemeralMessage: wrapped(textOf("hello"))}, nil, dropDisappearing},
		"a timer (field)":    {about(&waE2E.ContextInfo{Expiration: proto.Uint32(86400)}), nil, dropDisappearing},
		"gone after reading": {about(&waE2E.ContextInfo{AfterReadDuration: proto.Uint32(30)}), nil, dropDisappearing},
		"an edit with a timer": {edited(&waE2E.Message{ExtendedTextMessage: &waE2E.ExtendedTextMessage{
			Text: proto.String("hello"), ContextInfo: &waE2E.ContextInfo{Expiration: proto.Uint32(86400)}}}), nil, dropDisappearing},
		"a key":          {&waE2E.Message{SenderKeyDistributionMessage: &waE2E.SenderKeyDistributionMessage{}}, nil, dropProtocol},
		"a setting":      {&waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{Type: waE2E.ProtocolMessage_EPHEMERAL_SETTING.Enum()}}, nil, dropProtocol},
		"a sticker":      {&waE2E.Message{StickerMessage: &waE2E.StickerMessage{}}, nil, dropUnsupported},
		"a location":     {&waE2E.Message{LocationMessage: &waE2E.LocationMessage{}}, nil, dropUnsupported},
		"nothing":        {&waE2E.Message{}, nil, dropUnsupported},
		"a closed edit":  {&waE2E.Message{SecretEncryptedMessage: &waE2E.SecretEncryptedMessage{}}, nil, dropUnreadable},
		"the old chats":  {&waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{HistorySyncNotification: &waE2E.HistorySyncNotification{}}}, in(testPhone), dropHistory},
		"privacy: a set": {&waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{Type: waE2E.ProtocolMessage_LIMIT_SHARING.Enum(), LimitSharing: limited}}, nil, dropPrivacy},
		"privacy: ours": {&waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{Type: waE2E.ProtocolMessage_LIMIT_SHARING.Enum(), LimitSharing: limited}},
			func(e *events.Message) { e.Info.IsFromMe = true }, dropPrivacy},
		"privacy: about":    {&waE2E.Message{Conversation: proto.String("hello"), MessageContextInfo: &waE2E.MessageContextInfo{LimitSharing: limited}}, nil, dropPrivacy},
		"privacy: about V2": {&waE2E.Message{Conversation: proto.String("hello"), MessageContextInfo: &waE2E.MessageContextInfo{LimitSharingV2: limited}}, nil, dropPrivacy},
		"privacy: wrapped": {&waE2E.Message{LimitSharingMessage: wrapped(&waE2E.Message{ProtocolMessage: &waE2E.ProtocolMessage{
			Type: waE2E.ProtocolMessage_LIMIT_SHARING.Enum()}})}, nil, dropPrivacy},
	} {
		t.Run(name, func(t *testing.T) {
			e := groupEvent(c.in)
			if c.change != nil {
				c.change(e)
			}
			if got, reason := readMessage(e); reason != c.want || got != (message{}) {
				t.Errorf("want %q, got %q with %+v", c.want, reason, got)
			}
		})
	}
}

// A member may turn the privacy off again. That message alone stops nothing.
func TestPrivacyOffStopsNothing(t *testing.T) {
	e := groupEvent(&waE2E.Message{
		Conversation:       proto.String("hello"),
		MessageContextInfo: &waE2E.MessageContextInfo{LimitSharing: &waCommon.LimitSharing{SharingLimited: proto.Bool(false)}},
	})
	if _, reason := readMessage(e); reason != keep {
		t.Errorf("got %q", reason)
	}
}

func TestAPhoneNeverComesFromALID(t *testing.T) {
	for name, c := range map[string]struct {
		sender, alt types.JID
		want        string
	}{
		"a LID alone":          {testLID, types.EmptyJID, ""},
		"a LID with its phone": {testLID, testPhone, "919800000002"},
		"a phone with its LID": {testPhone, testLID, "919800000002"},
		"two LIDs":             {testLID, testLID, ""},
		"a hosted LID":         {types.NewJID("777000111222333", types.HostedLIDServer), types.EmptyJID, ""},
	} {
		e := groupEvent(textOf("hello"))
		e.Info.Sender, e.Info.SenderAlt = c.sender, c.alt
		if got, _ := readMessage(e); got.SenderPhone != c.want {
			t.Errorf("%s: got %q", name, got.SenderPhone)
		}
	}
	// Each device of one person is the same person.
	e := groupEvent(textOf("hello"))
	e.Info.Sender.Device = 12
	if got, _ := readMessage(e); got.SenderID != "777000111222333@lid" {
		t.Errorf("got %q", got.SenderID)
	}
}

func TestATextThatTheStoreCannotHoldIsCut(t *testing.T) {
	e := groupEvent(textOf("a\x00b" + strings.Repeat("é", maxBody)))
	e.Info.PushName = strings.Repeat("n", 500)
	got, _ := readMessage(e)
	if len([]rune(got.Body)) != maxBody || !strings.HasPrefix(got.Body, "abé") || len(got.SenderName) != maxLabel {
		t.Errorf("a body of %d and a name of %d characters", len([]rune(got.Body)), len(got.SenderName))
	}
}
