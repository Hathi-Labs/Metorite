package main

import (
	"net/http"
	"testing"

	"go.mau.fi/whatsmeow/types"
	"go.mau.fi/whatsmeow/types/events"
)

func phoneJID(user string) types.JID { return types.NewJID(user, types.DefaultUserServer) }
func lidJID(user string) types.JID   { return types.NewJID(user, types.HiddenUserServer) }

func TestThePeopleOfAGroup(t *testing.T) {
	mine := []types.JID{myPhone, myLID}
	self := types.GroupParticipant{JID: myLID.ToNonAD(), LID: myLID.ToNonAD()}
	asha := types.GroupParticipant{JID: lidJID("300000000000001"), LID: lidJID("300000000000001"), PhoneNumber: phoneJID("919800000001")}
	hidden := types.GroupParticipant{JID: lidJID("300000000000002")}
	byPhone := types.GroupParticipant{JID: phoneJID("919800000003")}
	group := func(count int, people ...types.GroupParticipant) *types.GroupInfo {
		return &types.GroupInfo{JID: testGroup, ParticipantCount: count, Participants: people}
	}

	got := peopleIn(group(4, self, asha, hidden, byPhone), mine)
	want := []person{
		{Phone: "919800000001", LID: "300000000000001@lid"},
		// The digits of a LID never become a phone.
		{LID: "300000000000002@lid"},
		{Phone: "919800000003"},
	}
	if !got.Whole || len(got.People) != len(want) {
		t.Fatalf("%+v", got)
	}
	for i := range want {
		if got.People[i] != want[i] {
			t.Errorf("person %d: %+v", i, got.People[i])
		}
	}
	// This device goes by its phone too.
	if got := peopleIn(group(2, types.GroupParticipant{JID: myPhone.ToNonAD()}, asha), mine); !got.Whole || len(got.People) != 1 {
		t.Errorf("this device by its phone: %+v", got)
	}
	for name, g := range map[string]*types.GroupInfo{
		"WhatsApp counts more people":    group(12, self, asha),
		"only a count":                   group(12),
		"nobody at all":                  group(0),
		"a person with no address":       group(2, self, types.GroupParticipant{}),
		"this device is not in the list": group(1, asha),
	} {
		if peopleIn(g, mine).Whole {
			t.Errorf("%s: the list says that it is whole", name)
		}
	}
}

func TestTheAskForPeopleNamesOneGroup(t *testing.T) {
	if got, ok := peopleOf([]byte(`{"group":"120363000000000001@g.us"}`)); !ok || got != testGroup {
		t.Errorf("%v %v", got, ok)
	}
	for _, bad := range []string{
		``, `{}`, `null`, `[]`, `{"group":""}`, `{"group":"919800000001@s.whatsapp.net"}`, `{"group":"@g.us"}`,
		`{"group":"120363000000000001@g.us","org":"x"}`, `{"group":"120363000000000001@g.us"}{}`,
	} {
		if _, ok := peopleOf([]byte(bad)); ok {
			t.Errorf("took %q", bad)
		}
	}
}

// The control path: the org of the signed header picks the device.
func TestThePeoplePath(t *testing.T) {
	b := newControlBench(t, newDoor(t, 200), 2)
	ask := `{"group":"` + testGroup.String() + `"}`
	if got := b.callWith(t, pathPeople, testOrg, ask); got.status != http.StatusConflict || got.body["error"] != "not_connected" {
		t.Errorf("no device: %d %v", got.status, got.body)
	}
	b.call(t, pathPair, testOrg)
	dev := b.device(t, testOrg)
	id := types.NewJID("15550000001", types.DefaultUserServer)
	id.Device = 12
	dev.self.ID = &id
	b.on(t, testOrg, &events.PairSuccess{ID: id})
	b.on(t, testOrg, &events.Connected{})
	b.fake(t, testOrg).groups = []*types.GroupInfo{{JID: testGroup, ParticipantCount: 2, Participants: []types.GroupParticipant{
		{JID: phoneJID("15550000001")}, {JID: phoneJID("919800000001")},
	}}}
	got := b.callWith(t, pathPeople, testOrg, ask)
	people, _ := got.body["people"].([]any)
	if got.status != 200 || got.body["whole"] != true || len(people) != 1 || people[0].(map[string]any)["phone"] != "919800000001" {
		t.Errorf("%d %v", got.status, got.body)
	}
	if got := b.callWith(t, pathPeople, otherOrg, ask); got.status != http.StatusConflict {
		t.Errorf("another org read the group: %d %v", got.status, got.body)
	}
	if got := b.callWith(t, pathPeople, testOrg, `{"group":"120363000000000009@g.us"}`); got.status != http.StatusConflict || got.body["error"] != "not_in_group" {
		t.Errorf("a group with no device: %d %v", got.status, got.body)
	}
	if got := b.callWith(t, pathPeople, testOrg, `{}`); got.status != http.StatusUnauthorized {
		t.Errorf("no group: %d", got.status)
	}
}
