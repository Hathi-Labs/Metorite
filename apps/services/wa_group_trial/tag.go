package main

import (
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
