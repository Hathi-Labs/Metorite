package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"slices"

	"go.mau.fi/whatsmeow/types"
)

// The people of one group (FO-71b part 2, whatsapp_assistant_channel.md section
// 19.3). Mira posts nothing to a group that holds a person whom nobody knows,
// so a list that is not whole must say so.

const maxPeople = 2000 // contract/v2/people.schema.json

type peopleBody struct {
	People []person `json:"people"`
	Whole  bool     `json:"whole"`
}

// person has the phone, when WhatsApp gives one, and the LID. Each has its own
// field, so the gateway never takes a LID for a phone.
type person struct {
	Phone string `json:"phone,omitempty"`
	LID   string `json:"lid,omitempty"`
}

// peopleOf reads the group of a request (people_request.schema.json).
func peopleOf(plain []byte) (types.JID, bool) {
	var ask struct {
		Group string `json:"group"`
	}
	d := json.NewDecoder(bytes.NewReader(plain))
	d.DisallowUnknownFields()
	if d.Decode(&ask) != nil || d.Decode(&struct{}{}) != io.EOF {
		return types.JID{}, false
	}
	group, err := types.ParseJID(ask.Group)
	return group, err == nil && group.User != "" && group.Server == types.GroupServer
}

// people gives the persons of one group of the device of the org. A group that
// this device is not in gets a 409, as a device that is not connected does.
func (f *fleet) people(ctx context.Context, org string, group types.JID) (int, any) {
	all, mine, ok := f.joined(ctx, org)
	if !ok || len(mine) == 0 {
		return http.StatusConflict, errorBody{Error: "not_connected"}
	}
	for _, g := range all {
		if g.JID == group {
			if g.ParticipantCount == 0 {
				// LIVE: only a real group shows if WhatsApp always counts. The
				// list then proves less, and the log says so.
				f.log.Print("WhatsApp gave no count of the people of a group")
			}
			return http.StatusOK, peopleIn(g, mine)
		}
	}
	return http.StatusConflict, errorBody{Error: "not_in_group"}
}

// peopleIn leaves out this device. The list is whole when it holds this device,
// each person that WhatsApp counts, and an address for each one.
func peopleIn(g *types.GroupInfo, mine []types.JID) peopleBody {
	out := peopleBody{People: []person{}, Whole: g.ParticipantCount <= len(g.Participants)}
	found := false
	for _, p := range g.Participants {
		ids := []types.JID{p.JID, p.LID, p.PhoneNumber}
		if slices.ContainsFunc(ids, func(id types.JID) bool { return isOneOf(id, mine) }) {
			found = true
			continue
		}
		one := person{Phone: phoneOf(p.PhoneNumber, p.JID), LID: lidOf(p.LID, p.JID)}
		switch {
		case one == person{}:
			out.Whole = false
		case len(out.People) == maxPeople:
			out.Whole = false
		default:
			out.People = append(out.People, one)
		}
	}
	out.Whole = out.Whole && found
	return out
}

func isOneOf(id types.JID, mine []types.JID) bool {
	return id.User != "" && slices.ContainsFunc(mine, func(m types.JID) bool { return m.ToNonAD() == id.ToNonAD() })
}

// lidOf gives the first LID of the addresses, with no device number.
func lidOf(addresses ...types.JID) string {
	for _, a := range addresses {
		if a.Server == types.HiddenUserServer && a.User != "" {
			return a.ToNonAD().String()
		}
	}
	return ""
}
