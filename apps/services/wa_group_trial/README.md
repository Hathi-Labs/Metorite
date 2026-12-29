# wa_group_trial: the WhatsApp link service

This service holds one linked WhatsApp device for each org that connects its company number. It gives each group message to the gateway. It sends two things only: the answer of Mira to a message that tagged her (FO-71b), and a direct message to a linked member of the same org (WN-10, D286, off by default). An admin connects the number from the page Team chats (D272). No person pairs a number in a server terminal.

`project-docs/specs/team_chats.md` §7.12 is the spec. The slice of this service is TC-WA-2 (task 6218). The rules TR3, TR5, TR6 and TR8 of `project-docs/specs/front_office_apps.md` §2.7 still bind it.

It uses whatsmeow, an unofficial WhatsApp client. WhatsApp can block a number that uses it. The page shows that risk to the admin before the first scan.

## The wire, version 2

`team_chats.md` §7.12.2 owns the bytes. `contract/v2/` holds the schemas and the vectors, and the gateway tests against the same files. Version 1 is gone.

- **The keys.** HKDF-SHA256 takes two keys of 32 bytes from `WA_GROUP_TRIAL_SECRET`, with an empty salt. The info of the seal key is `metorite-wa-seal-v2`, and the info of the sign key is `metorite-wa-sign-v2`.
- **Each body is sealed.** AES-256-GCM seals it with a random nonce of 12 bytes, and binds the text `<time>.<path>.<org>` to it (the AAD). The envelope is `{"v":2,"n":<nonce>,"c":<sealed bytes>}`, in standard base64.
- **Each request is signed.** The headers are `X-Metorite-Time`, `X-Metorite-Org` and `X-Metorite-Signature`. The signature is an HMAC over `<time>.<path>.<org>.` and the raw envelope.
- **Each answer is sealed and signed.** The seal binds the text `answer.<status>.<signature of the request>`, and `X-Metorite-Answer` is the HMAC of the same text. So an answer fits one request and one status only.
- **The org comes from the signed header.** No body names an org.

`seal_test.go` makes each vector byte for byte. `gateway_test.go` proves that a body of the service is the plain text of its vector.

### The service calls the gateway

| Path | Body |
|---|---|
| `/internal/team-chats/ingest` | A batch of messages, or a gap. Each one names the `device` |
| `/internal/team-chats/direct` | One direct message: a link message, or a text of a linked member. `direct.schema.json`. The answer is `{"person":"linked"}` or `{"person":"none"}` |
| `/internal/team-chats/wa-event` | `{"device","event","name"}`. The events are `paired`, `connected`, `disconnected`, `logged_out` and `banned` |

| Answer of the door | What the service does |
|---|---|
| 2xx, sealed and signed | The gateway has the message. The service acknowledges it to WhatsApp |
| 404, sealed and signed | The door is off for this org. The service drops the message and acknowledges it |
| 503, each other answer, an answer with no good seal or signature, or no answer | The service keeps the message and acknowledges nothing. That device leaves WhatsApp and tries again later. The line of each other device moves on |

A 204 carries no body, so it carries no sealed answer. The service takes it as "not taken".

**The order of a new device (rule 10).** After a pairing, the service sends `paired` with the new JID first. It sends `connected`, with the name of the number, at each new connection. No message of a device goes before the gateway takes both with a signed 2xx. A held message waits in the line of its device until then. A device of the old layout passes the same way after `adopt`, and its `connected` makes its device row.

The service sends `logged_out`, `banned` and `disconnected` when a device stops. It tries each one 8 times in the background, and no message waits for it.

**A batch.** The service sends one message in each batch. It cuts each text to 65,536 characters, and each label to 200, before it sends. A body is 1 MiB at most.

### The gateway calls the service

The control address is `WA_GROUP_TRIAL_CONTROL`, default `127.0.0.1:8096`. The service refuses to start on an address that is not loopback. It answers a peer that is not loopback with a 403. Each call is a POST, sealed and signed. Its body is `{}`, but for `/v2/people`, `/v2/answer`, `/v2/direct` and `/v2/direct-mode`.

| Path | Answer |
|---|---|
| `/v2/pair` | 200 `{"state":"pairing"}`, also when a pairing runs already. 409 `{"error":"exists"}` when the org has a paired device, or while a logout removes one. 429 `{"error":"full"}` past the cap. 503 `{"state":"none"}` when the store or the folder does not open |
| `/v2/status` | 200 `{"state","qr","qr_expires_at","name","device"}`. The state is `none`, `pairing`, `connected`, `disconnected`, `logged_out` or `banned`. `qr` comes only while a code runs |
| `/v2/groups` | 200 `{"groups":[{"id","title","size"}]}`. 409 `{"error":"not_connected"}` |
| `/v2/cancel` | 200 with the status body. `none` when the pairing ended. The current state when a device is paired, because a cancel never logs a paired device out |
| `/v2/people` | 200 `{"people":[{"phone","lid"}],"whole"}` for the group that the body names: `{"group":"<JID>"}`. It leaves out this device. `whole` is false when a person can be missing. 409 `{"error":"not_connected"}` or `{"error":"not_in_group"}` |
| `/v2/answer` | Posts plain text that quotes one message. The body is `{"group","to","id","text"}`: the group, the message that it answers, the id of the answer and the text. 200 `{"sent_at","sender_id"}`. 409 when nothing was posted: `not_connected`, `not_in_group`, `no_message`, `too_old`, `stopped`, `busy`, `store` or `answered`. 502 `{"error":"unsure"}` when WhatsApp may have it. `send.go` holds the rules. Never ask twice for one answer |
| `/v2/direct` | Sends one plain text to one linked member. The body is `{"to","id","kind","text"}`: the phone, the id, `nudge` or `answer`, and the text. 200 `{"sent_at"}`. 409 when nothing was sent: `not_connected`, `off`, `busy`, `sent`, `not_linked`, `no_message`, `too_soon`, `day_limit` or `store`. 502 `{"error":"unsure"}` when WhatsApp may have it. Never ask twice for one id |
| `/v2/direct-mode` | The body is `{"on":true}` or `{"on":false}`, and the answer is the same. 409 `{"error":"not_connected"}` when the org has no running device |
| `/v2/logout` | 200 `{"state":"none"}`. The service logs the device out at WhatsApp, stops it and deletes its folder. With no answer of WhatsApp, the folder goes all the same |
| Each path | 401 for a bad time, signature or envelope, with no answer header |

**The direct messages (`direct.go`, `team_chats.md` §7.12.8).** They are off for each device until the gateway sets the mark with `/v2/direct-mode`. With no mark, the service drops each direct message as before.

- A direct message goes to the gateway only when it is a link message, or when the address of its sender is on the list `direct_people`. The gateway puts a person on that list, and takes one off, with its answer.
- `/v2/direct` sends to a person of the list only, at the address that the person wrote from.
- `direct_store.go` holds the limits. They count the marks in `direct_sent`, so they hold after a restart.
- A door that fails never stops the groups. The message waits in memory for one hour, and WhatsApp keeps it too.

**The QR.** The service keeps the newest code of whatsmeow in memory only. It forgets the code on a success, a cancel or a time-out. No log and no file gets it.

**A phone scanned the code.** The state stays `pairing`, with no `qr`, until the first connection. A cancel then logs the new device out.

## Many devices

The state folder holds one folder for each org:

```text
/var/lib/acb-wa-group-trial/
  lock                         one copy of the service at a time
  devices/<org id>/session.db  the encrypted session store of that device
  devices/<org id>/state.json  its counts, its last error code and its marks
```

- **Each store records its org.** The table `device_org` holds it. The service refuses a store whose org is not the name of its folder. So a store of org A in the folder of org B does not open.
- **An org id is a lowercase UUID.** The service checks it before it joins a path.
- **One device stops alone.** A logout, a ban, an old client, a lost stream or a panic touches one device only. Each device has its own goroutines, its own lock and its own line. The process never exits for one device.
- **A logout or a ban of WhatsApp** deletes the session store of that device. Its `state.json` keeps the mark `ended`, so `/v2/status` says `logged_out` or `banned` until a new pairing.
- **Another end**, such as a lost stream or a connection that breaks again and again, stops that device until the next start of the service. Its store stays.
- **At each start** the service opens each device folder. A folder that does not open stays as it is, and the service goes on without it. With no device, the service starts idle and waits.
- **A new pairing never deletes a store.** When the folder of the org holds a store that did not open, the pairing moves it to `devices/.refused-<org id>-<time>` (0700). The start skips each folder whose name starts with a dot.

## The cap

`WA_GROUP_TRIAL_MAX_DEVICES` is the cap, default 20. A mark of a logout or a ban does not count.

`memory_test.go` measured it on 2026-12-12, in `golang:1.26` on aroh-dev-1. Each device was a real encrypted store with a paired device in it, and a real whatsmeow client with no connection:

| Devices | RSS | Go heap in use |
|---|---|---|
| 0 | 18.8 MiB | 2.7 MiB |
| 1 | 24.0 MiB | 3.0 MiB |
| 20 | 34.9 MiB | 4.7 MiB |

A connected device holds more: the socket, the keys of each group, the caches of whatsmeow and up to 4 SQLite connections. Only a live SIM shows that number. So the unit sets `MemoryMax=512M` and `GOMEMLIMIT=400MiB`. That leaves about 20 MiB for each of 20 connected devices. Measure the unit with `systemctl status acb-wa-group-trial` after the first live week, and set the numbers again.

To measure again:

```bash
docker run --rm -v "$PWD:/src" -w /src golang:1.26 go test -run TestMeasureTheMemory -v . -args -measure
```

## What it keeps and what it drops

It keeps the text of a group message, a caption, the question of a poll, an edit and a delete. A file and a voice note come as a message with no file.

**It downloads a voice note or a file only on a request of the gateway.** The answer to a message may hold `voice`, the ids of the notes whose audio the gateway wants. With no such answer, the service downloads nothing. `TEAM_CHATS_VOICE_ORGS` of the gateway is the switch, and it is empty by default.

- A note holds 10 minutes and 16 MB at most. The service reads the claims of the sender, and it cuts the download at the size that the sender claimed. For a note over a limit, it sends `too_long` and no audio.
- The audio, its key and its path live in memory only. No log and no file gets them.
- Two notes run at one time, over all devices, and one for each device. So one busy group holds up no other org. Of two notes over 4 MB, one waits. Two notes of 16 MB took 430 MiB in `TestMeasureTwoNotes`. A note of 16 MB beside one of 4 MB took 350 MiB at most.
- A note never holds a message. A failed note gets no second try, and its message stays a label.
- A delete that the gateway took ends the fetch of its note.
- `state.json` counts `voice_sent` and `voice_lost`, with the short code of the last loss in `last_voice_error`.

**A photo, a video, an audio file and a document** travel the same way (`files.go`, `team_chats.md` §7.15). The answer to a message may hold `files`, the ids whose file the gateway wants. `TEAM_CHATS_FILES_ORGS` of the gateway is the switch, and it is empty by default.

- A file holds 16 MB at most. For a larger one, the service sends `too_large` and no bytes. The same goes for a file over 4 MB whose sender claims a smaller one.
- A file and a voice note share the places above. So one large item runs at a time, of either kind.
- 100 files and 50 notes of one device may wait. An album never takes the place of a note. But one device runs one item at a time, so a note waits for the files before it. One more file gets no download, and `file_lost` counts it.
- `state.json` counts `file_sent` and `file_lost`, with the last code in `last_file_error`.
- `TestMeasureTwoFiles` ran a file of 16 MB beside one of 4 MB (2026-12-24, `GOMEMLIMIT=400MiB`). In 60 runs over the five kinds, the most at one time was 358 MB. One kind varies by about 120 MB between runs, because the clean-up of Go comes at another time. So one run proves nothing. CI skips this measure, so run it by hand after a change of the path:

```bash
docker run --rm -e GOMEMLIMIT=400MiB -v "$PWD:/src" -w /src golang:1.26 go test -run 'TestMeasureTwoFiles/song' -v . -args -measure
```

**A tag is one yes or no.** A new message that mentions the linked device has `mentions_me`. The service compares the mention data of WhatsApp with the phone JID and the LID of its own device (`tag.go`). It never reads the text for a tag, and it never sends who else is mentioned. The field is on the wire only when it is true.

It drops the rest, and keeps a count of each:

- A 1:1 chat, but for the direct messages above. A status, a channel and the old messages.
- A reaction, a vote, a view-once message and a message with a timer.
- Its own messages, and a message that did not decrypt.
- A sticker, a place, a contact and each other kind.

It stops a group that has Advanced Chat Privacy on. One member can turn that on, so the owner can read the group again with `resume`. A delete always passes, because it only takes text away. It passes in a stopped group, in a group with a timer, and from the phone of the SIM.

It drops a message whose id is empty after the clean of the text, and counts it as `bad_id`. The gateway refuses such a message.

A **gap** says that the record may miss messages there. An `offline` gap names no group: the service was away for 5 minutes or more. An `undecryptable` gap names the group and the message. `state.json` keeps the start of a time away until the gateway takes its gap.

## The settings

The service reads six settings. A missing or unsafe value stops the start with exit 78.

| Name | Value |
|---|---|
| `WA_GROUP_TRIAL_GATEWAY` | `http://127.0.0.1:8080`. Only a loopback address starts |
| `WA_GROUP_TRIAL_SECRET` | 32 characters or more. The gateway holds the same one |
| `WA_GROUP_TRIAL_KEY_FILE` | The file with the key of the session stores, from `openssl rand -hex 64` |
| `WA_GROUP_TRIAL_STATE_DIR` | The state folder. The default is `/var/lib/acb-wa-group-trial` |
| `WA_GROUP_TRIAL_CONTROL` | The control address. The default is `127.0.0.1:8096`. Only a loopback address starts |
| `WA_GROUP_TRIAL_MAX_DEVICES` | The cap, from 1 to 200. The default is 20 |

## The commands

| Command | What it does |
|---|---|
| `wa_group_trial run` | Holds each device, and answers the control address. The unit runs it |
| `wa_group_trial adopt <org id>` | Moves the device of the old layout into `devices/<org id>/`. It keeps the pairing |
| `wa_group_trial resume <org id> <group id>` | Reads a stopped group of that device again, after the next start. It keeps the pairing |

The terminal commands `pair` and `groups` are gone. The pairing and the list of the groups are in the app.

`adopt` refuses when `devices/<org id>/` exists, when no old store exists, and when the old store holds no paired device. `adopt` and `resume` take the lock of the state folder, so they refuse while the unit runs.

| Exit code | Meaning |
|---|---|
| 0 | The service stopped on request, or a command ended well |
| 1 | A failure, such as a control address that does not open. systemd starts it again, five times in one hour at most |
| 78 | A missing or unsafe setting. systemd does not start it again |

The unit sets `MemorySwapMax=0` and `LimitCORE=0`. The keys sit in the memory of the process, and no key protects swap or a core file.

## The first start on production

Each step is an owner act (TR10). `deploy/hostinger/wa_group_trial.sh` holds the commands. Run each one on the production box, in the checkout, with sudo.

Before you start, these must be true:

- TC-WA-1 is live, so the gateway has the door and the control client.
- The gateway reads `WA_GROUP_TRIAL_SECRET` from the app env.

One number is paired on production already, in the old layout (`/var/lib/acb-wa-group-trial/session.db`). Its org is `02cf1f16-10fe-4b99-8a22-7dfa7c2e5978`.

| Step | Command | What it does |
|---|---|---|
| 1 | `sudo bash deploy/hostinger/wa_group_trial.sh install` | Builds the binary, and makes the user, the key and the env file. It keeps a key and a secret that exist. It starts nothing |
| 2 | `sudo bash deploy/hostinger/wa_group_trial.sh adopt 02cf1f16-10fe-4b99-8a22-7dfa7c2e5978` | Writes a tar of the state folder to `/var/backups/acb-wa-group-trial/` (folder 0700, file 0600), then moves the old device into the folder of that org |
| 3 | `sudo systemctl enable --now acb-wa-group-trial` | Starts the unit now and at each boot. This is the last TR10 act |
| 4 | `sudo bash deploy/hostinger/wa_group_trial.sh status` | Shows that the unit is active, and the counts of each device |

At its first start the service sends `paired` and then `connected` for the moved device. The gateway makes the device row of that org then.

To end the service, run `sudo systemctl disable --now acb-wa-group-trial`. Then delete the state folder.

## What each release does

The release runs `scripts/vps_apply.sh` on the box. Its step "The WhatsApp link service" does this:

1. It asks `systemctl is-enabled acb-wa-group-trial`.
2. When the unit is **not enabled**, it prints one line and does nothing more. It builds nothing, and it never enables or starts the unit.
3. When the unit is **enabled**, it runs `wa_group_trial.sh release`. That command checks the same thing again. Then it builds the binary of this commit in `golang:1.26.12`, with Docker on the box. It installs the binary in `/usr/local/lib/acb-wa-group-trial/`, installs the unit file of this commit and reloads systemd. Then `systemctl try-restart` loads the new binary. A unit that the owner stopped stays stopped.
4. A failed build or start prints a line that starts with `!!`. It does not fail the deploy. Each device keeps its messages at WhatsApp until the service is back.

Later in the same run, the BO-23 loop copies each unit file of the repo to `/etc/systemd/system/`. It starts no service.

## What only a real SIM can prove

The code marks these points LIVE. No test can prove them without a SIM.

- WhatsApp sends a message again after a new connect, when nobody acknowledged it.
- Which field shows Advanced Chat Privacy, and if each message carries it.
- What a secret edit of a newer client holds inside.
- If the pairing asks for a passkey. The pairing then ends, and the page shows "none".
- How often a group message carries the phone of a sender who shows as a LID.
- If the list of the groups gives the LID of each admin, so that `by_admin` finds an admin who shows as a LID.
- If a delete that an admin makes on the phone of the SIM comes to the service as our own message.
- The memory of a connected device, and of 20 of them.
- How often a direct message carries both the LID and the phone of its sender. A link message with only one of them links nobody.
- That a direct message reaches the phone, and that WhatsApp does not block the number at this volume.
- When whatsmeow fills in the name of the number after a new pairing. The service sends `connected` again when the name comes.

## The tests

```bash
docker run --rm -v "$PWD:/src" -w /src golang:1.26 sh -c 'go vet ./... && go test ./...'
```

pr-check runs them when a file of this folder changes. `tests/unit/test_wa_trial_isolation.py` holds the rules of TR3 and of TC-WA-2. It reads the files that `sources.txt` names.

| File | What it proves |
|---|---|
| `seal_test.go` | Each vector of `contract/v2`, byte for byte. A changed org, byte, path or time is refused |
| `control_test.go` | Loopback only, a 401 for a bad call, the pairing, the cancel, the logout, the cap, and no QR in a log |
| `devices_test.go` | Two devices: each message goes with the header of its own org. A logout, a ban or a panic of one device leaves the other. A store in the wrong folder does not open. `adopt` on a copy of a state folder |
| `log_test.go` | A log line shows its numbers, and no text, name, phone, JID or QR |
| `ack_test.go` | The real whatsmeow client holds back the acknowledgement until the gateway has the message |
| `direct_test.go` | With no mark, nothing goes in or out. A stranger gets nothing. Each limit, also after a restart. A door that fails leaves the groups alone. Two orgs. No text stays |
| `listen_test.go` | Two functions send, each with one caller. The source calls no other method of the client that sends |

## Third-party modules

| Module | Version | Licence |
|---|---|---|
| `go.mau.fi/whatsmeow` | commit `c9d56b97bb4c`, 2026-12-09 | MPL-2.0 |
| `go.mau.fi/libsignal` | v0.2.3 | **GPL-3.0** |
| `go.mau.fi/util` | v0.11.1 | MPL-2.0 |
| `github.com/ncruces/go-sqlite3` | v0.38.2 | MIT |
| `github.com/ncruces/go-sqlite3-wasm/v6` | v6.7.35401 | MIT-0 |
| `google.golang.org/protobuf` | v1.36.12 | BSD-3-Clause |

whatsmeow brings the rest, and `go.mod` pins each version. MIT: `argo-go`, `orderedmap`, `go-colorable`, `go-isatty`, `zerolog`, `gqlparser` and `julianday`. BSD-3-Clause: `edwards25519`, `uuid` and `golang.org/x`. ISC: `coder/websocket`. Apache-2.0: `goid`. The QR module of the terminal pairing is gone.

⚠️ **The GPL.** whatsmeow needs `libsignal`, and `log.go` names it too. So the binary holds GPL-3.0 code. We build it on our own box and run it there, and we give the binary to nobody. Keep it so. Never ship the binary to a customer, and never put it in an image that leaves our boxes.

The two `ncruces` modules must match. With a wrong pair, the first query panics and each test of the store fails. Change both together.

The session store is AES-256-XTS of `golang.org/x/crypto`, through the `xts` file system of `go-sqlite3`. It hides the content. The record of the org in each store stops a store in the wrong folder.
