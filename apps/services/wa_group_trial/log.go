package main

import (
	"io"
	"log"
	"strconv"
	"strings"
	"time"

	signalLog "go.mau.fi/libsignal/logger"
	waLog "go.mau.fi/whatsmeow/util/log"
)

// quietLog prints what whatsmeow warns about, and fills in only the values
// that cannot name a person. Its warnings carry phone numbers, names, JIDs and
// whole nodes. So a number, a boolean and a time span print. Each other value
// prints as <x>, and an error as <err> ("Failed to send receipt for <x>: <err>").
type quietLog struct{ out *log.Logger }

func (q quietLog) Warnf(pattern string, args ...any) { q.out.Print("whatsmeow: ", fill(pattern, args)) }
func (q quietLog) Errorf(pattern string, args ...any) {
	q.out.Print("whatsmeow: ", fill(pattern, args))
}
func (q quietLog) Infof(string, ...any)    {}
func (q quietLog) Debugf(string, ...any)   {}
func (q quietLog) Sub(string) waLog.Logger { return q }

const (
	hidden    = "<x>"
	hiddenErr = "<err>"
	noValue   = "<?>"
)

// fill reads a pattern of fmt. It never calls a String or an Error method of
// a value, because that text may hold a JID or a name.
func fill(pattern string, args []any) string {
	out := make([]byte, 0, len(pattern)+16)
	next := 0
	for i := 0; i < len(pattern); i++ {
		c := pattern[i]
		if c != '%' {
			out = append(out, c)
			continue
		}
		if i+1 < len(pattern) && pattern[i+1] == '%' {
			out = append(out, '%')
			i++
			continue
		}
		// The flags, the width and the precision, then the verb.
		j := i + 1
		for j < len(pattern) && strings.IndexByte("+-# 0123456789.", pattern[j]) >= 0 {
			j++
		}
		if j >= len(pattern) {
			out = append(out, pattern[i:]...)
			break
		}
		verb := pattern[j]
		i = j
		if next >= len(args) {
			out = append(out, noValue...)
			continue
		}
		out = append(out, shown(verb, args[next])...)
		next++
	}
	return string(out)
}

// shown is one value as the log may show it.
func shown(verb byte, v any) string {
	if verb == 'T' || verb == 'p' {
		return hidden
	}
	switch v := v.(type) {
	case error:
		return hiddenErr
	case bool:
		return strconv.FormatBool(v)
	case time.Duration:
		return v.String()
	case int:
		return strconv.FormatInt(int64(v), 10)
	case int8:
		return strconv.FormatInt(int64(v), 10)
	case int16:
		return strconv.FormatInt(int64(v), 10)
	case int32:
		return strconv.FormatInt(int64(v), 10)
	case int64:
		return strconv.FormatInt(v, 10)
	case uint:
		return strconv.FormatUint(uint64(v), 10)
	case uint8:
		return strconv.FormatUint(uint64(v), 10)
	case uint16:
		return strconv.FormatUint(uint64(v), 10)
	case uint32:
		return strconv.FormatUint(uint64(v), 10)
	case uint64:
		return strconv.FormatUint(v, 10)
	case float32:
		return strconv.FormatFloat(float64(v), 'g', 4, 32)
	case float64:
		return strconv.FormatFloat(v, 'g', 4, 64)
	}
	// A string, a JID, a node, a byte slice and each named type. A named int,
	// such as a reason code, could have a String method that prints a name,
	// so it is hidden too.
	return hidden
}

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
