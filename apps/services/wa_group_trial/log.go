package main

import (
	"io"
	"log"

	signalLog "go.mau.fi/libsignal/logger"
	waLog "go.mau.fi/whatsmeow/util/log"
)

// quietLog prints what whatsmeow warns about, without one value. Its warnings
// carry phone numbers, names and whole nodes, so only the fixed pattern of the
// warning leaves the process ("Failed to send receipt for %s: %v").
type quietLog struct{ out *log.Logger }

func (q quietLog) Warnf(pattern string, _ ...any)  { q.out.Print("whatsmeow: ", pattern) }
func (q quietLog) Errorf(pattern string, _ ...any) { q.out.Print("whatsmeow: ", pattern) }
func (q quietLog) Infof(string, ...any)            {}
func (q quietLog) Debugf(string, ...any)           {}
func (q quietLog) Sub(string) waLog.Logger         { return q }

// silence closes two more doors. The Signal library prints the text of each
// error to stdout, and net/http prints to the standard logger.
func silence() {
	log.SetOutput(io.Discard)
	var none signalLog.Loggable = noSignalLog{}
	signalLog.Setup(&none)
}

type noSignalLog struct{}

func (noSignalLog) Debug(_, _ string)   {}
func (noSignalLog) Info(_, _ string)    {}
func (noSignalLog) Warning(_, _ string) {}
func (noSignalLog) Error(_, _ string)   {}
func (noSignalLog) Configure(string)    {}
