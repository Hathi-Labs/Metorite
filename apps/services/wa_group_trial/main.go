// Command wa_group_trial listens to the WhatsApp groups of one company number
// and gives their messages to the gateway. It sends nothing (FO-70a).
//
// It uses an unofficial WhatsApp client, as one bounded internal trial of
// Hathi Labs (D241.15). Never run it for a customer.
// Spec: project-docs/specs/front_office_apps.md section 2.7.
package main

import (
	"context"
	"errors"
	"io"
	"log"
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
	exitEnded   = 77 // a logout, a ban or a replaced session. The unit never restarts on it
	exitRefused = 78 // a missing or unsafe setting. The unit never restarts on it
)

const usage = "use: wa_group_trial pair | groups | run | resume <group id>"

// groupID is the shape of a group id that `resume` takes.
var groupID = regexp.MustCompile(`^[0-9]{1,40}(-[0-9]{1,20})?@g\.us$`)

func main() {
	syscall.Umask(0o077)
	silence()
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	os.Exit(start(ctx, os.Args[1:], os.Getenv, os.Stdout, log.New(os.Stderr, "", 0)))
}

func start(ctx context.Context, args []string, getenv func(string) string, screen *os.File, out *log.Logger) int {
	refuse := func(why string) int {
		out.Print("refused to start: ", why)
		return exitRefused
	}
	resume := len(args) == 2 && args[0] == "resume"
	if !resume && (len(args) != 1 || (args[0] != "pair" && args[0] != "groups" && args[0] != "run")) {
		return refuse(usage)
	}
	if resume && !groupID.MatchString(args[1]) {
		return refuse("`resume` takes a group id, as `groups` shows it")
	}
	// A QR code and a group name go on a screen, and never into a log.
	if args[0] != "run" && !resume && !isTerminal(screen) {
		return refuse("`" + args[0] + "` needs a terminal")
	}
	c, err := loadConfig(getenv)
	if err != nil {
		return refuse(err.Error())
	}
	if os.MkdirAll(c.stateDir, 0o700) != nil {
		return refuse("the state folder does not open")
	}
	lock, err := lockFolder(c.stateDir)
	if err != nil {
		return refuse(err.Error())
	}
	defer lock.Close()
	quiet := quietLog{out}
	sessions, err := openStore(ctx, filepath.Join(c.stateDir, storeFile), c.storeKey, quiet)
	if err != nil {
		return refuse(err.Error())
	}
	defer sessions.Close()
	if resume {
		// It needs no WhatsApp and no paired device. The unit must be stopped,
		// and the lock above proves that it is.
		was, err := sessions.resumeGroup(ctx, args[1])
		if err != nil {
			return refuse(errStoreOpen.Error())
		}
		if !was {
			out.Print("that group was not stopped")
		} else {
			out.Print("the group is read again after the next start")
		}
		return exitDone
	}
	device, err := sessions.GetFirstDevice(ctx)
	if err != nil {
		return refuse(errStoreOpen.Error())
	}
	if paired := device.ID != nil; paired == (args[0] == "pair") {
		if paired {
			return refuse("a device is paired already")
		}
		return refuse("no device is paired. Use `pair` first")
	}
	stopped, err := sessions.stoppedGroups(ctx)
	if err != nil {
		return refuse(errStoreOpen.Error())
	}

	if args[0] == "run" {
		st, away := runState(filepath.Join(c.stateDir, stateFile))
		st.stoppedGroups(len(stopped))
		r := &relay{
			ctx: ctx, gateway: newGateway(c), store: sessions, state: st, log: out,
			stopped: stopped, pause: pauseFor, awayFrom: away,
		}
		r.device = newLinkedDevice(device, quiet, r.onEvent)
		return listen(ctx, r)
	}

	connected := make(chan struct{}, 1)
	linked := newLinkedDevice(device, quiet, leaveForRun(connected))
	if args[0] == "pair" {
		err = pair(ctx, linked, connected, screen)
	} else {
		err = listGroups(ctx, linked, stopped, connected, screen)
	}
	if err != nil {
		out.Print(err)
		return exitFailed
	}
	return exitDone
}

// runState starts the state file of a run. It carries the start of a time
// away that the gateway has not taken, so a second restart still knows it.
func runState(path string) (*state, time.Time) {
	away := lastSaved(path)
	st := newState(path)
	if !away.IsZero() {
		st.away(away)
	}
	return st, away
}

// listen runs until a signal, or until the relay ends the process.
func listen(ctx context.Context, r *relay) int {
	ended := make(chan int, 1)
	r.end = func(code int) {
		select {
		case ended <- code:
		default:
		}
	}
	defer r.state.connected(false)
	if err := r.device.Connect(); err != nil {
		r.state.failed("whatsapp_connect")
		r.log.Print("WhatsApp did not answer")
		return exitFailed
	}
	defer r.device.Disconnect()
	tick := time.NewTicker(30 * time.Second)
	defer tick.Stop()
	for {
		select {
		case <-ctx.Done():
			return exitDone
		case code := <-ended:
			return code
		case <-tick.C:
			r.state.save()
		}
	}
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

func isTerminal(f *os.File) bool {
	info, err := f.Stat()
	return err == nil && info.Mode()&os.ModeCharDevice != 0
}
