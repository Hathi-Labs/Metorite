package main

import (
	"go.mau.fi/whatsmeow/proto/waE2E"
	"google.golang.org/protobuf/proto"
)

// maxFiles is the files of one device that may wait or run. One more gets no
// fetch, and its message stays a label (project-docs/specs/team_chats.md section
// 7.15.3). Only the path and the keys wait, so a place costs less than 3 KB.
const maxFiles = 100

// maxPath is the longest download path of a file. A real one is about 200
// characters. The sender writes it, and it waits in memory.
const maxPath = 2048

// mediaFile is what whatsmeow needs for a download, and the claimed length. The
// type of the message tells whatsmeow which key opens the file.
type mediaFile interface {
	GetDirectPath() string
	GetMediaKey() []byte
	GetFileSHA256() []byte
	GetFileEncSHA256() []byte
	GetFileLength() uint64
}

// fileBody is the plain body of a file request (contract/v2/file.schema.json).
// The gateway knows the name from the message, and the type from the bytes.
type fileBody struct {
	Device   string `json:"device"`
	GroupID  string `json:"group_id"`
	ID       string `json:"id"`
	Data     []byte `json:"data,omitempty"` // base64 in JSON
	TooLarge bool   `json:"too_large,omitempty"`
}

// fileOf keeps the few fields of a photo, a video, an audio file or a document
// that a download needs. It gives nil for each other message. A view-once
// message never comes here, because readMessage drops it.
func fileOf(id string, m *waE2E.Message) *voiceNote {
	var f mediaFile
	switch {
	case m.GetImageMessage() != nil:
		i := m.GetImageMessage()
		f = &waE2E.ImageMessage{
			DirectPath: proto.String(i.GetDirectPath()), MediaKey: i.GetMediaKey(),
			FileSHA256: i.GetFileSHA256(), FileEncSHA256: i.GetFileEncSHA256(),
			FileLength: proto.Uint64(i.GetFileLength()),
		}
	case m.GetVideoMessage() != nil:
		f = videoOf(m.GetVideoMessage())
	case m.GetPtvMessage() != nil:
		f = videoOf(m.GetPtvMessage())
	case m.GetDocumentMessage() != nil:
		d := m.GetDocumentMessage()
		f = &waE2E.DocumentMessage{
			DirectPath: proto.String(d.GetDirectPath()), MediaKey: d.GetMediaKey(),
			FileSHA256: d.GetFileSHA256(), FileEncSHA256: d.GetFileEncSHA256(),
			FileLength: proto.Uint64(d.GetFileLength()),
		}
	case m.GetAudioMessage() != nil && !m.GetAudioMessage().GetPTT():
		f = audioOf(m.GetAudioMessage())
	default:
		return nil
	}
	return &voiceNote{id: id, file: f}
}

func videoOf(v *waE2E.VideoMessage) *waE2E.VideoMessage {
	return &waE2E.VideoMessage{
		DirectPath: proto.String(v.GetDirectPath()), MediaKey: v.GetMediaKey(),
		FileSHA256: v.GetFileSHA256(), FileEncSHA256: v.GetFileEncSHA256(),
		FileLength: proto.Uint64(v.GetFileLength()),
	}
}

// small says that the path and the keys of a file have the size of real ones.
func (n *voiceNote) small() bool {
	return n.sealed() && len(n.file.GetDirectPath()) <= maxPath
}

// asked is the list of the answer that may name this item. A file in the list
// of the notes is no request, and the other way round.
func (n *voiceNote) asked(a stored) []string {
	if n.voice {
		return a.Voice
	}
	return a.Files
}

// body is the path and the plain body of the request with this item.
func (n *voiceNote) body(device, group string, data []byte, over bool) (string, any) {
	if n.voice {
		return voicePath, voiceBody{Device: device, GroupID: group, ID: n.id, Audio: data, TooLong: over}
	}
	return filePath, fileBody{Device: device, GroupID: group, ID: n.id, Data: data, TooLarge: over}
}
