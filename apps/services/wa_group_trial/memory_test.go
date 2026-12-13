package main

import (
	"context"
	"flag"
	"log"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"testing"

	waLog "go.mau.fi/whatsmeow/util/log"
)

var measureMemory = flag.Bool("measure", false, "measure the memory of 1 and 20 devices")

// TestMeasureTheMemory gives the numbers of README.md "The cap". Each device
// is a real encrypted store with a paired device in it, and a real whatsmeow
// client that is not connected. Only a live SIM shows a connected device.
//
//	go test -run TestMeasureTheMemory -v . -args -measure
func TestMeasureTheMemory(t *testing.T) {
	if !*measureMemory {
		t.Skip("give -args -measure to measure")
	}
	ctx := context.Background()
	root := t.TempDir()
	quiet := quietLog{log.New(&syncBuffer{}, "", 0)}
	base := measure()
	t.Logf("no device: %s", base)
	var keep []any
	for n := 1; n <= 20; n++ {
		org := "00000000-0000-4000-8000-" + strings.Repeat("0", 10) + strconv.Itoa(10+n)
		dir := filepath.Join(root, org)
		if err := os.MkdirAll(dir, 0o700); err != nil {
			t.Fatal(err)
		}
		s, err := openDeviceStore(ctx, storePath(dir), org, testKey, true, waLog.Noop)
		if err != nil {
			t.Fatal(err)
		}
		self := testDevice(t, s, "1555000"+strconv.Itoa(1000+n), "10000000000"+strconv.Itoa(1000+n))
		if _, err := s.stoppedGroups(ctx); err != nil {
			t.Fatal(err)
		}
		client := newLinkedDevice(self, quiet, func(any) bool { return true })
		keep = append(keep, s, client)
		if n == 1 || n == 20 {
			t.Logf("%d devices: %s", n, measure())
		}
	}
	runtime.KeepAlive(keep)
}

type memory struct{ heap, sys, rss uint64 }

func (m memory) String() string {
	mb := func(b uint64) string { return strconv.FormatFloat(float64(b)/(1<<20), 'f', 1, 64) + " MiB" }
	return "heap in use " + mb(m.heap) + ", from the OS " + mb(m.sys) + ", RSS " + mb(m.rss)
}

func measure() memory {
	runtime.GC()
	runtime.GC()
	var s runtime.MemStats
	runtime.ReadMemStats(&s)
	m := memory{heap: s.HeapInuse, sys: s.Sys}
	raw, _ := os.ReadFile("/proc/self/status")
	for _, line := range strings.Split(string(raw), "\n") {
		if f := strings.Fields(line); len(f) == 3 && f[0] == "VmRSS:" {
			kb, _ := strconv.ParseUint(f[1], 10, 64)
			m.rss = kb << 10
		}
	}
	return m
}
