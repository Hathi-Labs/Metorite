// Command wa_group_trial holds one linked WhatsApp device for each org that
// connects its company number in the app (D272). It gives each group message
// to the gateway. It posts two things only: the answer of Mira to a tag
// (send.go), and a direct message to a linked member of that org (direct.go).
//
// It uses an unofficial WhatsApp client. The page shows the risk before the
// first scan. Spec: project-docs/specs/team_chats.md section 7.12.
package main

import (
	"context"
	"errors"
	"io"
	"log"
	"net"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"syscall"
	"time"
)

const (
	exitDone    = 0
	exitFailed  = 1  // systemd starts the service again, with a limit
	exitRefused = 78 // a missing or unsafe setting. The unit never restarts on it
)

const usage = "use: wa_group_trial run | adopt <org id> | resume <org id> <group id>"

// groupID is the shape of a group id that `resume` takes.
var groupID = regexp.MustCompile(`^[0-9]{1,40}(-[0-9]{1,20})?@g\.us$`)

func main() {
	syscall.Umask(0o077)
	silence()
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	os.Exit(start(ctx, os.Args[1:], os.Getenv, log.New(os.Stderr, "", 0)))
}

func start(ctx context.Context, args []string, getenv func(string) string, out *log.Logger) int {
	refuse := func(why string) int {
		out.Print("refused to start: ", why)
		return exitRefused
	}
	switch {
	case len(args) == 1 && args[0] == "run":
	case len(args) == 2 && args[0] == "adopt":
		if !orgShape.MatchString(args[1]) {
			return refuse("`adopt` takes an org id: a lowercase UUID")
		}
	case len(args) == 3 && args[0] == "resume":
		if !orgShape.MatchString(args[1]) || !groupID.MatchString(args[2]) {
			return refuse("`resume` takes an org id and a group id")
		}
	default:
		return refuse(usage)
	}
	c, err := loadConfig(getenv)
	if err != nil {
		return refuse(err.Error())
	}
	if os.MkdirAll(filepath.Join(c.stateDir, devicesDir), 0o700) != nil {
		return refuse("the state folder does not open")
	}
	// One copy only: two clients on one session end each other. `adopt` and
	// `resume` need the unit stopped, and this lock proves that it is.
	lock, err := lockFolder(c.stateDir)
	if err != nil {
		return refuse(err.Error())
	}
	defer lock.Close()
	switch args[0] {
	case "adopt":
		if err := adopt(ctx, c, args[1], quietLog{out}); err != nil {
			return refuse(err.Error())
		}
		out.Print("the device moved to its org folder, and it keeps its pairing")
		return exitDone
	case "resume":
		return resume(ctx, c, args[1], args[2], out)
	}
	k, err := newKeys(c.secret)
	if err != nil {
		return refuse("the keys of the wire do not derive")
	}
	listener, err := listenControl(c.control)
	if err != nil {
		out.Print("the control address does not open")
		return exitFailed
	}
	if _, err := os.Stat(filepath.Join(c.stateDir, storeFile)); err == nil {
		out.Print("a store of the old layout waits for `adopt <org id>`, and the service does not read it")
	}
	f := newFleet(ctx, c, newGateway(c, k), out)
	started := f.load()
	out.Printf("listening on loopback port %s with %d devices", portOf(c.control), started)
	return serve(ctx, f, listener, &control{keys: k, fleet: f, log: out, now: time.Now})
}

// serve runs until a signal. A device that ends never ends the process.
func serve(ctx context.Context, f *fleet, l net.Listener, c *control) int {
	defer f.shutdown()
	tick := time.NewTicker(30 * time.Second)
	defer tick.Stop()
	served := make(chan error, 1)
	go func() { served <- serveControl(ctx, l, c) }()
	for {
		select {
		case <-ctx.Done():
			<-served
			return exitDone
		case err := <-served:
			if err != nil {
				c.log.Print("the control address stopped")
				return exitFailed
			}
			return exitDone
		case <-tick.C:
			f.saveAll()
		}
	}
}

// resume reads a stopped group of one device again. It needs no WhatsApp.
func resume(ctx context.Context, c config, org, group string, out *log.Logger) int {
	dir := filepath.Join(c.stateDir, devicesDir, org)
	if _, err := os.Stat(storePath(dir)); err != nil {
		out.Print("refused to start: that org has no device")
		return exitRefused
	}
	s, err := openDeviceStore(ctx, storePath(dir), org, c.storeKey, false, quietLog{out})
	if err != nil {
		out.Print("refused to start: ", err)
		return exitRefused
	}
	defer s.Close()
	was, err := s.resumeGroup(ctx, group)
	switch {
	case err != nil:
		out.Print("refused to start: ", errStoreOpen)
		return exitRefused
	case !was:
		out.Print("that group was not stopped")
	default:
		out.Print("the group is read again after the next start")
	}
	return exitDone
}

// lockFolder stops a second copy. Two clients on one session end each other.
func lockFolder(dir string) (io.Closer, error) {
	f, err := os.OpenFile(filepath.Join(dir, "lock"), os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return nil, errors.New("the state folder does not open")
	}
	if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		_ = f.Close()
		return nil, errors.New("another copy of the service is running")
	}
	return f, nil
}
