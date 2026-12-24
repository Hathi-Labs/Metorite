package main

import (
	"slices"

	"go.mau.fi/whatsmeow/proto/waE2E"
	"go.mau.fi/whatsmeow/types"
)

// tagged says whether a message mentions one of the ids of this device (FO-71b,
// whatsapp_assistant_channel.md section 19.3). It reads the mention data of
// WhatsApp only, and never the text: anybody can type "@" and a name. "All" is
// no tag, because it names nobody. One device has a phone JID and a LID, and a
// group uses one of the two, so both count.
func tagged(m *waE2E.Message, mine []types.JID) bool {
	for _, raw := range contextInfoOf(m).GetMentionedJID() {
		named, err := types.ParseJID(raw)
		if err != nil || named.User == "" {
			continue
		}
		for _, id := range mine {
			if !id.IsEmpty() && id.ToNonAD() == named.ToNonAD() {
				return true
			}
		}
	}
	return false
}

// tagged tells if a message of the batch has the tag.
func (b batch) tagged() bool {
	return slices.ContainsFunc(b.Messages, func(m message) bool { return m.MentionsMe })
}

// untagged gives the batch with no tag. The batch that waits keeps its own.
func (b batch) untagged() batch {
	b.Messages = slices.Clone(b.Messages)
	for i := range b.Messages {
		b.Messages[i].MentionsMe = false
	}
	return b
}
