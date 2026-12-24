package main

import (
	"strings"
	"time"

	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
)

// drop is the reason why a message stays in this process. The state file holds
// a count for each reason, and nothing more.
type drop string

const (
	keep             drop = ""
	dropDirect       drop = "direct"        // a 1:1 chat
	dropStatus       drop = "status"        // a status, or a broadcast list
	dropChannel      drop = "channel"       // a WhatsApp channel
	dropHistory      drop = "history"       // the old messages that the phone offers
	dropOwn          drop = "own"           // from the number of this service
	dropPrivacy      drop = "privacy"       // Advanced Chat Privacy is on
	dropViewOnce     drop = "view_once"     //
	dropDisappearing drop = "disappearing"  // the message or the group has a timer
	dropReaction     drop = "reaction"      //
	dropVote         drop = "vote"          //
	dropProtocol     drop = "protocol"      // keys and settings, with no content
	dropUnreadable   drop = "undecryptable" //
	dropUnsupported  drop = "unsupported"   // a kind that the trial does not keep
	dropNotLinked    drop = "not_linked"    // the gateway answered 404
	dropBadID        drop = "bad_id"        // an id that is empty after clean()
)

// The store of the gateway takes at most this many characters
// (team_chats.md section 3). A longer value is cut here, because a batch that
// the gateway refuses holds each message behind it.
const (
	maxBody  = 65536
	maxLabel = 200
	maxName  = 100 // the name of a number in a wa-event or a status
)

// readMessage maps one WhatsApp message to the wire, or says why not.
func readMessage(e *events.Message) (message, drop) {
	m := e.Message
	// A delete always passes: it only takes text away. So the privacy of a
	// group and our own number do not stop it. An admin may delete from the
	// phone of the company SIM.
	// REVOKE is the zero value, so the key must be there too.
	change := m.GetProtocolMessage()
	deletes := change != nil && change.GetType() == waE2E.ProtocolMessage_REVOKE && change.GetKey() != nil
	if !deletes && e.Info.Chat.Server == types.GroupServer && (sharingLimited(e.RawMessage) || sharingLimited(m)) {
		return message{}, dropPrivacy
	}
	if reason := whereFrom(e); reason != keep && !(deletes && reason == dropOwn) {
		return message{}, reason
	}
	out := message{
		ID:          clean(e.Info.ID, maxLabel),
		Op:          "new",
		SentAt:      e.Info.Timestamp.UTC().Format(time.RFC3339),
		SenderID:    clean(e.Info.Sender.ToNonAD().String(), maxLabel),
		SenderPhone: phoneOf(e.Info.Sender, e.Info.SenderAlt),
		SenderName:  clean(e.Info.PushName, maxLabel),
	}
	// The gateway refuses an empty id, and one refusal holds each message
	// behind it. So the test runs on the text after clean(), never before.
	if out.ID == "" || out.SenderID == "" {
		return message{}, dropBadID
	}
	switch {
	case change == nil:
	case deletes:
		out.Op, out.Kind = "delete", "system"
		// by_admin comes from the list of the group admins (relay.go). The
		// attribute of the stanza is not proof.
		if out.TargetID = clean(change.GetKey().GetID(), maxLabel); out.TargetID == "" {
			return message{}, dropBadID
		}
		return out, keep
	case change.GetType() == waE2E.ProtocolMessage_MESSAGE_EDIT:
		out.Op = "edit"
		if out.TargetID = clean(change.GetKey().GetID(), maxLabel); out.TargetID == "" {
			return message{}, dropBadID
		}
		m = change.GetEditedMessage()
	default:
		return message{}, dropProtocol
	}
	if e.IsViewOnce || viewOnce(m) {
		return message{}, dropViewOnce
	}
	about := contextInfoOf(m)
	if e.IsEphemeral || about.GetExpiration() > 0 || about.GetAfterReadDuration() > 0 {
		return message{}, dropDisappearing
	}
	if about.GetIsGroupStatus() {
		return message{}, dropStatus
	}
	kind, body, file := contentOf(m)
	if kind == "" {
		return message{}, whyEmpty(m)
	}
	out.Kind, out.Body, out.MediaName = kind, clean(body, maxBody), clean(file, maxLabel)
	// A reply may quote another chat, such as a status. That id is not ours.
	if at := about.GetRemoteJID(); at == "" || at == e.Info.Chat.String() {
		out.ReplyToID = clean(about.GetStanzaID(), maxLabel)
	}
	return out, keep
}

// whereFrom keeps only the group messages of other people. whatsmeow sets
// IsGroup for a broadcast too, so only the server of the chat says "group".
func whereFrom(e *events.Message) drop {
	switch {
	case e.RawMessage.GetProtocolMessage().GetHistorySyncNotification() != nil,
		e.Message.GetProtocolMessage().GetHistorySyncNotification() != nil:
		return dropHistory
	case e.Info.Chat.Server == types.BroadcastServer:
		return dropStatus
	case e.Info.Chat.Server == types.NewsletterServer:
		return dropChannel
	case e.Info.Chat.Server != types.GroupServer:
		return dropDirect
	case e.Info.IsFromMe:
		return dropOwn
	}
	return keep
}

// phoneOf gives the digits of a phone. A LID is digits too, and it is never a
// phone, so only an address of the phone server counts.
func phoneOf(addresses ...types.JID) string {
	for _, a := range addresses {
		if a.Server == types.DefaultUserServer && a.User != "" && strings.Trim(a.User, "0123456789") == "" {
			return a.User
		}
	}
	return ""
}

// contentOf gives the kind, the text and the file name of a message that the
// trial keeps. A voice note has no text, and only its own path fetches it, when
// the gateway asks (voice.go). The same holds for a file (files.go).
func contentOf(m *waE2E.Message) (kind, body, file string) {
	switch {
	case m.GetConversation() != "":
		return "text", m.GetConversation(), ""
	case m.GetExtendedTextMessage().GetText() != "":
		return "text", m.GetExtendedTextMessage().GetText(), ""
	case m.GetImageMessage() != nil:
		return "media", m.GetImageMessage().GetCaption(), ""
	case m.GetVideoMessage() != nil:
		return "media", m.GetVideoMessage().GetCaption(), ""
	case m.GetPtvMessage() != nil:
		return "media", m.GetPtvMessage().GetCaption(), ""
	case m.GetDocumentMessage() != nil:
		return "media", m.GetDocumentMessage().GetCaption(), m.GetDocumentMessage().GetFileName()
	case m.GetAudioMessage().GetPTT():
		return "voice", "", ""
	case m.GetAudioMessage() != nil:
		return "media", "", ""
	case pollOf(m).GetName() != "":
		return "text", pollOf(m).GetName(), ""
	}
	return "", "", ""
}

func pollOf(m *waE2E.Message) *waE2E.PollCreationMessage {
	for _, p := range []*waE2E.PollCreationMessage{
		m.GetPollCreationMessage(), m.GetPollCreationMessageV2(), m.GetPollCreationMessageV3(),
		m.GetPollCreationMessageV5(), m.GetPollCreationMessageV6(),
	} {
		if p != nil {
			return p
		}
	}
	if inner := m.GetPollCreationMessageV4().GetMessage(); inner != nil {
		return pollOf(inner)
	}
	return nil
}

func contextInfoOf(m *waE2E.Message) *waE2E.ContextInfo {
	switch {
	case m.GetExtendedTextMessage() != nil:
		return m.GetExtendedTextMessage().GetContextInfo()
	case m.GetImageMessage() != nil:
		return m.GetImageMessage().GetContextInfo()
	case m.GetVideoMessage() != nil:
		return m.GetVideoMessage().GetContextInfo()
	case m.GetPtvMessage() != nil:
		return m.GetPtvMessage().GetContextInfo()
	case m.GetDocumentMessage() != nil:
		return m.GetDocumentMessage().GetContextInfo()
	case m.GetAudioMessage() != nil:
		return m.GetAudioMessage().GetContextInfo()
	}
	return pollOf(m).GetContextInfo()
}

func viewOnce(m *waE2E.Message) bool {
	return m.GetImageMessage().GetViewOnce() || m.GetVideoMessage().GetViewOnce() ||
		m.GetPtvMessage().GetViewOnce() || m.GetAudioMessage().GetViewOnce() ||
		m.GetExtendedTextMessage().GetViewOnce()
}

// sharingLimited says whether a message shows that Advanced Chat Privacy is on
// in its chat. LIVE: only a real group can prove which of these fields it sets.
func sharingLimited(m *waE2E.Message) bool {
	if m == nil {
		return false
	}
	change, about := m.GetProtocolMessage(), m.GetMessageContextInfo()
	if change.GetType() == waE2E.ProtocolMessage_LIMIT_SHARING &&
		(change.GetLimitSharing() == nil || change.GetLimitSharing().GetSharingLimited()) {
		return true
	}
	return about.GetLimitSharing().GetSharingLimited() || about.GetLimitSharingV2().GetSharingLimited() ||
		sharingLimited(m.GetLimitSharingMessage().GetMessage())
}

func whyEmpty(m *waE2E.Message) drop {
	switch {
	case m.GetReactionMessage() != nil, m.GetEncReactionMessage() != nil:
		return dropReaction
	case m.GetPollUpdateMessage() != nil:
		return dropVote
	case m.GetSecretEncryptedMessage() != nil:
		return dropUnreadable
	case m.GetSenderKeyDistributionMessage() != nil:
		return dropProtocol
	}
	return dropUnsupported
}

// clean cuts a text, and takes out what Postgres cannot hold.
func clean(s string, max int) string {
	s = strings.ReplaceAll(strings.ToValidUTF8(s, "\uFFFD"), "\x00", "")
	if runes := []rune(s); len(runes) > max {
		return string(runes[:max])
	}
	return s
}
