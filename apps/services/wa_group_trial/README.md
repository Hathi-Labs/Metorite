# wa_group_trial: the listen-only WhatsApp group service

This service sits in the WhatsApp groups of one company number. It gives each group message to the gateway, and it sends nothing.

It uses whatsmeow, an unofficial WhatsApp client. D241.15 allows it as one bounded internal trial of Hathi Labs. **Never run it for a customer.** The rules are TR1 to TR10 in `project-docs/specs/front_office_apps.md` §2.7. The slice is FO-70a (task 4484).

Nothing here is a copy of `apps/services/whatsapp_bridge`. FO-70d deletes that bridge.

## The wire contract

FO-71a (task 4485) builds the other side from this section. Two files hold the body:

- `contract/ingest.schema.json` is the schema.
- `contract/example.json` is one example with a new message, an edit and a delete.

The request is `POST {WA_GROUP_TRIAL_GATEWAY}/internal/team-chats/ingest`.

| Header | Value |
|---|---|
| `Content-Type` | `application/json` |
| `X-Metorite-Time` | The time of the request, in seconds since 1970 |
| `X-Metorite-Signature` | `sha256=` and the hex of an HMAC-SHA256 |

The HMAC runs over the time, one dot and the raw bytes of the body. Its key is `WA_GROUP_TRIAL_SECRET`, as UTF-8 text. Check the raw bytes, and never a body that you parsed and wrote again. Use this example in a test:

```text
secret     example-example-example-example-
time       1765432100
body       {"group_id":"120363000000000001@g.us","messages":[]}
signature  sha256=866290b8ac49a9acf97bba5b2e58fc7dfc2180d0536146bcc1982b6e5e30b793
```

The example shows the signature only. A real batch holds one message or more. The body names no organization, because the gateway knows which one (TR1).

| Answer | What the service does |
|---|---|
| 2xx | The gateway has the message. The service acknowledges it to WhatsApp |
| 404 | The door is off, or no admin linked the group. The service drops the message and acknowledges it |
| Each other answer, or no answer | The service keeps the message and acknowledges nothing. It leaves WhatsApp and tries again |

The other side must know six things:

1. **A message may come twice.** The same `id` adds nothing the second time.
2. **One refusal stops the line.** A 400 or a 422 holds each message behind it. So answer 2xx for a message that you do not want, and count it.
3. **Check who edits.** Apply an edit only when its sender is the sender of the target. Anybody in the group can name any target.
4. **Check who deletes.** Apply a delete from the sender of the target, or one with `by_admin` true.
5. **One person has two ids.** A sender shows as a LID in one message and as a phone in the next.
6. **Trust no field.** Other people wrote each text. Never log a body, a name, a phone or a group id.

The service signs each new try with a new time.

## What it keeps and what it drops

It keeps the text of a group message, a caption, the question of a poll, an edit and a delete. A file and a voice note come as a message with no file.

It drops the rest, and keeps a count of each:

- A 1:1 chat, a status, a channel and the old messages.
- A reaction, a vote, a view-once message and a message with a timer.
- Its own messages, and a message that did not decrypt.
- A sticker, a place, a contact and each other kind.

It stops a group that has Advanced Chat Privacy on. To read such a group again, delete the state folder and pair again.

## The settings

The service reads four settings. A missing or unsafe value stops the start.

| Name | Value |
|---|---|
| `WA_GROUP_TRIAL_GATEWAY` | `http://127.0.0.1:8080`. Only a loopback address starts |
| `WA_GROUP_TRIAL_SECRET` | 32 characters or more. The gateway holds the same one |
| `WA_GROUP_TRIAL_KEY_FILE` | The file with the key of the session store, from `openssl rand -hex 64` |
| `WA_GROUP_TRIAL_STATE_DIR` | The state folder. The default is `/var/lib/acb-wa-group-trial` |

## The commands

| Command | What it does |
|---|---|
| `wa_group_trial pair` | Shows a QR code on the screen |
| `wa_group_trial groups` | Lists the groups on the screen, and stores nothing |
| `wa_group_trial run` | Listens |

| Exit code | Meaning |
|---|---|
| 0 | The service stopped on request |
| 1 | A failure. systemd starts it again, five times in one hour at most |
| 77 | WhatsApp ended the link: a logout, a ban or an old client. systemd does not start it again |
| 78 | A missing or unsafe setting, or no paired device. systemd does not start it again |

Stop the unit before you use `pair` or `groups`. Only one copy runs at a time.

The state folder holds two files:

- `session.db` is the encrypted session store. whatsmeow also keeps the names and the phones of the people in the groups there.
- `state.json` holds the connection, its last time, the counts and the last error code. It holds no text, no name, no phone and no group id.

## The first start

Each step here is an owner act (TR10). The unit is `deploy/hostinger/acb-wa-group-trial.service`. A deploy copies the unit file to the box, and nothing starts it.

1. Build the binary with `CGO_ENABLED=0 go build -trimpath -o wa_group_trial .`
2. Put it at `/usr/local/lib/acb-wa-group-trial/wa_group_trial`, owned by root.
3. Make the user with `useradd --system --shell /usr/sbin/nologin acb-wa-trial`.
4. Make `/etc/acb-wa-group-trial`, owned by root with the mode 0700.
5. Put `store.key` and `env` in it, each with the mode 0600.
6. Pair the phone with the command below.
7. Run the same command with `groups` in place of `pair`, to see the group ids.
8. Start the unit.

```bash
sudo systemd-run --pty --collect --unit=acb-wa-pair \
  -p User=acb-wa-trial -p StateDirectory=acb-wa-group-trial -p StateDirectoryMode=0700 \
  -p EnvironmentFile=/etc/acb-wa-group-trial/env \
  -p LoadCredential=store-key:/etc/acb-wa-group-trial/store.key \
  -E WA_GROUP_TRIAL_KEY_FILE=/run/credentials/acb-wa-pair.service/store-key \
  /usr/local/lib/acb-wa-group-trial/wa_group_trial pair
```

To end the trial, unlink the device on the phone and delete the state folder.

## What only a real SIM can prove

The code marks these points LIVE. No test can prove them without a SIM.

- WhatsApp sends a message again after a new connect, when nobody acknowledged it.
- Which field shows Advanced Chat Privacy, and if each message carries it.
- What a secret edit of a newer client holds inside.
- If the pairing asks for a passkey. The command then ends with an error.
- How often a group message carries the phone of a sender who shows as a LID.

## The tests

```bash
docker run --rm -v "$PWD:/src" -w /src golang:1.26 sh -c 'go vet ./... && go test ./...'
```

pr-check runs them when a file of this folder changes. `tests/unit/test_wa_trial_isolation.py` holds the rules of TR3. It reads the files that `sources.txt` names.

`ack_test.go` is the proof of the acknowledgement. It runs the real whatsmeow client on a real encrypted message.

## Third-party modules

| Module | Version | Licence |
|---|---|---|
| `go.mau.fi/whatsmeow` | commit `c9d56b97bb4c`, 2026-12-09 | MPL-2.0 |
| `go.mau.fi/libsignal` | v0.2.3 | **GPL-3.0** |
| `go.mau.fi/util` | v0.11.1 | MPL-2.0 |
| `github.com/ncruces/go-sqlite3` | v0.38.2 | MIT |
| `github.com/ncruces/go-sqlite3-wasm/v6` | v6.7.35401 | MIT-0 |
| `github.com/skip2/go-qrcode` | 2020-06-17 | MIT |
| `google.golang.org/protobuf` | v1.36.12 | BSD-3-Clause |

whatsmeow brings the rest, and `go.mod` pins each version. MIT: `argo-go`, `orderedmap`, `go-colorable`, `go-isatty`, `zerolog`, `gqlparser` and `julianday`. BSD-3-Clause: `edwards25519`, `uuid` and `golang.org/x`. ISC: `coder/websocket`. Apache-2.0: `goid`.

⚠️ **The GPL.** whatsmeow needs `libsignal`, and `log.go` names it too. So the binary holds GPL-3.0 code. Nothing here gives the binary to another company. The owner decides what the GPL means for us.

The two `ncruces` modules must match. With a wrong pair, the first query panics and each test of the store fails. Change both together.

The session store is AES-256-XTS of `golang.org/x/crypto`, through the `xts` file system of `go-sqlite3`. It hides the content. It does not prove that nobody changed the file.
