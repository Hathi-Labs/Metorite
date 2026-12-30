package main

import (
	"go/ast"
	"go/parser"
	"go/token"
	"maps"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strconv"
	"strings"
	"testing"

	"go.mau.fi/whatsmeow"
)

// allowed is each method of the whatsmeow client that this source may name.
// None of them sends a read receipt or a presence, or joins a group. The
// pairing, the logout and the two sends are the exceptions: GetQRChannel and
// Connect pair a device, Logout ends one at WhatsApp (D272), and SendMessage
// posts the answer of Mira to a message that tagged her (FO-71b part 3) and a direct message to a linked
// member (WN-10). Download gets
// a voice note or a file that the gateway asked for (sections 7.11 and 7.15).
var allowed = []string{
	"AddEventHandlerWithSuccessStatus", "Connect", "DecryptSecretEncryptedMessage",
	"Disconnect", "Download", "GetJoinedGroups", "GetQRChannel", "Logout", "SendMessage", "SetMediaHTTPClient",
}

func sources(t *testing.T) map[string]*ast.File {
	t.Helper()
	names, err := filepath.Glob("*.go")
	if err != nil {
		t.Fatal(err)
	}
	out := map[string]*ast.File{}
	for _, name := range names {
		if strings.HasSuffix(name, "_test.go") {
			continue
		}
		f, err := parser.ParseFile(token.NewFileSet(), name, nil, parser.SkipObjectResolution)
		if err != nil {
			t.Fatal(err)
		}
		out[name] = f
	}
	if len(out) < 8 {
		t.Fatalf("the scan found only %d files", len(out))
	}
	return out
}

// The ban is every method of the client that is not on the list above. So a
// new method of a later whatsmeow is banned on the day that it comes.
func TestTheSourceSendsTwoThingsAndNothingElse(t *testing.T) {
	banned := map[string]bool{}
	for _, v := range []any{&whatsmeow.Client{}, &whatsmeow.DangerousInternalClient{}} {
		for i := range reflect.TypeOf(v).NumMethod() {
			banned[reflect.TypeOf(v).Method(i).Name] = true
		}
	}
	for _, must := range []string{"SendMessage", "MarkRead", "SendPresence", "SendChatPresence", "JoinGroupWithLink", "RevokeMessage", "BuildEdit"} {
		if !banned[must] {
			t.Fatalf("whatsmeow has no %s any more, so this scan proves nothing", must)
		}
	}
	for _, name := range allowed {
		delete(banned, name)
	}
	seen := map[string]bool{}
	posts := map[string]int{}
	for file, f := range sources(t) {
		ast.Inspect(f, func(n ast.Node) bool {
			if call, ok := n.(*ast.CallExpr); ok {
				switch fun := call.Fun.(type) {
				case *ast.SelectorExpr:
					if fun.Sel.Name == "SendMessage" {
						posts[file+" SendMessage"]++
					}
				case *ast.Ident:
					if fun.Name == "postAnswer" || fun.Name == "postDirect" {
						posts[file+" "+fun.Name]++
					}
				}
			}
			if use, ok := n.(*ast.SelectorExpr); ok {
				seen[use.Sel.Name] = true
				if banned[use.Sel.Name] {
					t.Errorf("%s uses %s of the whatsmeow client", file, use.Sel.Name)
				}
			}
			return true
		})
	}
	// Two functions post. Only the rules of send.go call the first one, and only
	// the rules of direct.go call the second one.
	if want := map[string]int{"whatsapp.go SendMessage": 2, "send.go postAnswer": 1, "direct.go postDirect": 1}; !maps.Equal(posts, want) {
		t.Errorf("the calls that post are %v, not %v", posts, want)
	}
	for _, name := range allowed {
		if !seen[name] {
			t.Errorf("no source uses %s, so take it off the list", name)
		}
	}
}

// One file holds the client, so one file shows all that we do with it.
func TestOneFileHoldsTheClient(t *testing.T) {
	for file, f := range sources(t) {
		for _, i := range f.Imports {
			if path, _ := strconv.Unquote(i.Path.Value); path == "go.mau.fi/whatsmeow" && file != "whatsapp.go" {
				t.Errorf("%s imports the whatsmeow client", file)
			}
		}
	}
	device := reflect.TypeFor[linkedDevice]()
	for i := range device.NumMethod() {
		if name := device.Method(i).Name; !slices.Contains(allowed, name) {
			t.Errorf("linkedDevice gained %s", name)
		}
	}
}

// The service reads its own settings only.
func TestTheSourceReadsItsOwnEnvironment(t *testing.T) {
	read := 0
	for file, f := range sources(t) {
		ast.Inspect(f, func(n ast.Node) bool {
			switch n := n.(type) {
			case *ast.SelectorExpr:
				if pkg, ok := n.X.(*ast.Ident); ok && pkg.Name == "os" && file != "main.go" &&
					slices.Contains([]string{"Getenv", "LookupEnv", "Environ", "ExpandEnv"}, n.Sel.Name) {
					t.Errorf("%s reads the environment", file)
				}
			case *ast.CallExpr:
				if fun, ok := n.Fun.(*ast.Ident); ok && fun.Name == "getenv" {
					read++
					name, ok := n.Args[0].(*ast.BasicLit)
					if !ok || !strings.HasPrefix(name.Value, `"WA_GROUP_TRIAL_`) {
						t.Errorf("%s reads a name that is not its own", file)
					}
				}
			}
			return true
		})
	}
	if read != 6 {
		t.Errorf("the source reads %d settings, not 6", read)
	}
}

// tests/unit/test_wa_trial_isolation.py reads the files of this list.
func TestTheListOfSourcesIsWhole(t *testing.T) {
	raw, err := os.ReadFile("sources.txt")
	if err != nil {
		t.Fatal(err)
	}
	have, err := filepath.Glob("*.go")
	if err != nil {
		t.Fatal(err)
	}
	slices.Sort(have)
	if listed := strings.Fields(string(raw)); !slices.Equal(listed, have) {
		t.Errorf("sources.txt does not name each Go file:\n%s", strings.Join(have, "\n"))
	}
}
