# Google Cloud for aroh: project, access, network and the dev box

<!-- ste-tier: strict -->

**Status:** the dev box `aroh-dev-1` runs, and its setup is finished
(2026-11-22, task 3899). `project-docs/HANDOFF.md` entries H-445 (step 4
only) to H-448 hold the open work. The Cloud SQL test instance (§4b, task
4238) has a script, and the instance does not exist yet (2026-11-28).
§4a: `prove_compute.sh` is built (task 5399, 2026-12-06). Nobody has run it on
the box yet.
**Verified:** 2026-11-22, by `gcloud` reads and checks on the box from the Mac of Ishaan Pilar (task 3899).
**Decisions:** D229 (the aroh name) and D230 (the dev box), in
`project-docs/work_plan.md` §3.

This page is the one reference for the Google Cloud setup. It states facts
and the command that re-checks each one. It holds no secret.

---

## 1. What this is

Another company wants the system on its own infrastructure. In that setting
the product takes the name **aroh**, not Metorite (D229). The Google Cloud project
holds that deployment. Today it holds one development box. Production still
runs on the Hostinger box and on Supabase (`deploy/hostinger/README.md`).

**The naming rule (D229).** Every Google Cloud resource takes the name `aroh`.
Examples: `aroh-vpc`, `aroh-dev-1`, `sa-aroh-dev`, the label `app=aroh`.
Google never changes a project ID, so the ID `metorite-513907` stays. The rule
covers Google Cloud only. It renames no code, no repo and no product text.

## 2. The project and who can act in it

| Item | Value |
|---|---|
| Project ID | `metorite-513907` (number `72341422828`) |
| Display name | "Metorite". The admin can change it to "aroh". |
| Billing | on |
| Region in use | Mumbai, `asia-south1`. Models use the location `global`. |
| Account on the PC | `vijay.v@dewin.in`, through `gcloud auth login` |
| Admin | the Google team (contact: Khan). We cannot read or change IAM. |

**What the account can do, 2026-11-19:**

| Can | Cannot |
|---|---|
| Vertex AI: call models | read or change the project IAM policy |
| create and change VMs, disks, networks, firewall rules, static IPs | create storage buckets |
| act as a service account (`iam.serviceAccounts.actAs`) | read logs |
| create Cloud SQL instances | SSH through IAP (`iap.tunnelInstances.accessViaIAP`) |
| create service accounts, API keys and secrets | give a role to a service account |

**Re-check one permission.** Send one permission per call. One bad name
rejects the whole list, and the answer then looks like "no access".

```bash
TOK=$(gcloud auth print-access-token)
curl -s -X POST -H "Authorization: Bearer $TOK" -H 'Content-Type: application/json' \
  -d '{"permissions":["compute.instances.create"]}' \
  https://cloudresourcemanager.googleapis.com/v1/projects/metorite-513907:testIamPermissions
```

An empty `{}` means "no". An HTTP 429 means the read quota is full, not "no".
Wait, then ask again.

**Org policy:** the organization blocks service account key files
(`iam.disableServiceAccountKeyCreation`). Use an attached service account, or
workload identity federation. The policy allows a public IP on a VM.

## 3. The network

| Resource | Value |
|---|---|
| VPC | `aroh-vpc`, custom subnets, regional routing |
| Subnet `aroh-dev` | `asia-south1`, `10.40.0.0/20`, Private Google Access on |
| Subnet `aroh-sandbox` | `asia-south1`, `10.40.32.0/20`, Private Google Access on (task 3912) |
| Firewall `aroh-vpc-allow-iap-ssh` | TCP 22 from `35.235.240.0/20` (Google IAP) to the tag `dev` |
| Firewall `aroh-vpc-allow-iap-ssh-sandbox` | TCP 22 from `35.235.240.0/20` (Google IAP) to the tag `sandbox` only (task 3912) |
| Cloud Router `aroh-router` | `asia-south1`, on `aroh-vpc`. It carries the NAT below (task 3912, 2026-11-25) |
| Cloud NAT `aroh-nat` | On `aroh-router`. Subnet list: `aroh-sandbox` only. Automatic external IPs. Logs: errors only. Outbound only, so it opens no inbound path (task 3912, Vijay's answer `e87c3a0c`) |
| Firewall `aroh-vpc-allow-tailscale-udp` | UDP 41641 from anywhere to the tag `dev`, so Tailscale links direct and not through a relay (task 3899) |
| Subnet `aroh-prod` | **The OLD production subnet** in this project: `asia-south1`, `10.40.16.0/20`. Production moved to the project `aroh-prod` on 2026-11-30 (§4c). This subnet, the old stopped `aroh-prod-1` and the three `aroh-vpc-*-prod` rules stay only until the new box works, then each is described and deleted (task 4257) |
| Firewall `aroh-vpc-allow-iap-ssh-prod` | TCP 22 from `35.235.240.0/20` (Google IAP) to the tag `prod` only (task 4257) |
| Firewall `aroh-vpc-allow-web-prod` | TCP 80 and 443 from anywhere to the tag `prod` only (task 4257) |
| Firewall `aroh-vpc-deny-internal-to-prod` | DENY of all traffic, priority 900, to the tag `prod`, from `10.40.0.0/13` without `aroh-prod` itself. So `aroh-dev`, `aroh-sandbox`, `aroh-test` and `aroh-sql` cannot reach the prod box (task 4257) |
| Subnet `aroh-test` | `asia-south1`, `10.40.48.0/20`, Private Google Access on. The test box `aroh-app-test` (AROH-2, task 4239) |
| Firewall `aroh-vpc-allow-web-app` | TCP 80 and 443 from `0.0.0.0/0` to the tag `aroh-app` only (AROH-2, task 4239) |
| Firewall `aroh-vpc-deny-internal-to-app` | INGRESS DENY all, priority 900, to the tag `aroh-app`, from every aroh range except `aroh-test` (AROH-2, task 4239) |
| Service account `sa-aroh-app-test` | The account of the VM `aroh-app-test`. No project role. It reads only `aroh-test-*` secrets, after the admin gives it the accessor role on each one (AROH-2, task 4239) |
| Firewall `aroh-vpc-tmp-ssh-office` | **Deleted** (2026-11-22). The `ufw` rule for the office IP on the box is gone too. |

**The address plan.** Keep `10.40.0.0/13` for aroh. No range may overlap
another, now or after a VPN joins a local network.

| Range | Use |
|---|---|
| `10.40.0.0/20` | `aroh-dev`, built |
| `10.40.16.0/20` | The old `aroh-prod` subnet in this project. It goes away when the new production box works (task 4257) |
| `10.44.0.0/20` | `aroh-prod` in the PROJECT `aroh-prod`, VPC `aroh-prod-vpc`: the production box `aroh-prod-1` (`10.44.0.2`) and the PSC endpoint of `aroh-sql-prod` (`10.44.0.10`). AROH-7, task 4257 |
| `10.40.32.0/20` | `aroh-sandbox`, the sandbox box, built (§4a). No public IP. |
| `10.40.48.0/20` | `aroh-test`, the test box `aroh-app-test`. `deploy/gcp/README.md` makes it (AROH-2, task 4239) |
| `10.41.0.0/16` | Cloud SQL private IP. With the PSC route (§4b), the subnet `aroh-sql` takes `10.41.0.0/24` of it |

Do not use these ranges. Local machines use them.

| Range | User |
|---|---|
| `192.168.0.0/16` | office and home networks (the PC is on `192.168.0.0/24`) |
| `172.16.0.0/12` | Docker and WSL |
| `100.64.0.0/10` | Tailscale |

**Resources that we did not make.** `metorite-vpc`, with `metorite-app-subnet`
(`10.0.1.0/24`) and `metorite-dev-subnet` (`10.0.2.0/24`), came from the Google
team on 2026-11-19. They are empty. Do not use them, and do not delete them.
H-447 asks the admin.

**The `default` network is unsafe.** Its rules open SSH and RDP to
`0.0.0.0/0`. Put no VM on it.

## 4. The dev box `aroh-dev-1` (D230)

| Setting | Value |
|---|---|
| Zone | `asia-south1-a` |
| Machine | `c2d-highcpu-32`: 32 vCPU, 64 GB, since the resize of 2026-11-28 06:25 UTC (read from the metadata server). It was `n2d-standard-16` before. |
| OS | Ubuntu 24.04 LTS (image family `ubuntu-2404-lts-amd64`) |
| Disk | `aroh-dev-1`, 300 GB `pd-balanced`, kept when the VM goes |
| Snapshots | `aroh-dev-daily`: 20:30 UTC each day, kept 7 days |
| Network | `aroh-dev`, internal `10.40.0.2`, external `34.47.154.167` (ephemeral) |
| Service account | `sa-aroh-dev@metorite-513907.iam.gserviceaccount.com`, scope `cloud-platform`, no roles yet (H-446) |
| Protection | Shielded VM, deletion protection |
| Labels and tag | `env=dev`, `app=aroh`, tag `dev` |
| Host name and Tailscale name | `aroh-dev-1` |

**Re-check it:**

```bash
gcloud compute instances describe aroh-dev-1 --project=metorite-513907 --zone=asia-south1-a \
  --format='yaml(status,machineType.basename(),labels,serviceAccounts[0].email,networkInterfaces[0].networkIP)'
```

**Why this size (D230).** The numbers come from `docs/dev_capacity.md` §3.

| Load at one time | Memory |
|---|---|
| Kept free for the system | 6 GB |
| One full local CI run (peak 17.7 GB) | 20 GB |
| One browser suite run | 8.5 GB |
| One `dev_up.sh` stack (estimate) | 3 GB |
| Eight agent lanes at 2 GB (estimate) | 16 GB |
| **Total** | **about 54 GB** |

Eight vCPU is too few. The home server ran its unit shards in 36 minutes,
against 14 on GitHub, when lanes and runners shared its CPU (2026-11-08).

**Cost, list price.** About USD 578 a month for `c2d-highcpu-32`
(`docs/aroh_gcp_plan.md` §2.5). Before the resize: about USD 326 a month. The console
showed `n2d-standard-4` at USD 81.42, and the 16-vCPU type of before the
resize costs four times that. The disk adds about USD 36. A stopped VM pays for its disk only.

**What the box must never hold:** customer data, production keys, or the
release timer. The home server keeps the release timer (`docs/home_box.md`).

## 4a. The sandbox box `aroh-sandbox-1` (task 3912)

**Why it is here.** The owner approved a GCP sandbox box on task 3912
(2026-11-23). This replaces the Hostinger KVM 2 of task 3786. It amends
D187 decision 5 and D130.7 for the sandbox box only. Production still runs
on Hostinger, so member data that a run reads also goes to Google.
`specs/agent_sandbox.md` §4.6 holds the design.

| Setting | Value |
|---|---|
| Zone | `asia-south1-a` |
| Machine | `n2d-standard-2`: 2 vCPU, 8 GB |
| OS | Ubuntu 24.04 LTS (image family `ubuntu-2404-lts-amd64`) |
| Disk | 50 GB `pd-balanced`. No snapshot policy, because the box keeps no tenant data at rest and can be rebuilt |
| Network | `aroh-sandbox`, internal `10.40.32.2`, **no external IP** |
| Service account | **None**, and no scopes. Code that escapes gVisor finds no metadata token |
| Protection | Shielded VM, deletion protection |
| Labels and tag | `env=sandbox`, `app=aroh`, tag `sandbox`. It has no `dev` tag, so the Tailscale rule does not reach it |
| SSH keys | Instance metadata only, with `block-project-ssh-keys=TRUE` |

**On the box (2026-11-23):**

- `ufw` denies all incoming traffic, except TCP 22 from `35.235.240.0/20`.
- Docker Engine 29.10.0, and gVisor `runsc` release-20261116.0. `runsc install` registered it in `/etc/docker/daemon.json`. The platform is systrap, which needs no KVM.
- `dockerd` listens only on `/var/run/docker.sock`. It has no TCP port.
- The setup used a temporary external IP for the installs, then deleted it.
- **Since 2026-11-25 12:33 UTC, the box reaches the internet outbound through Cloud NAT `aroh-nat`** (§3). The NAT covers only the subnet `aroh-sandbox`, so `aroh-dev` gets no NAT route. The box still has no external IP and no inbound path from the internet. Evidence: from `aroh-sandbox-1`, `curl` to `download.docker.com` returned 200, and `apt-get update` worked.

**Re-check it:**

```bash
gcloud compute instances describe aroh-sandbox-1 --project=metorite-513907 --zone=asia-south1-a \
  --format='yaml(status,machineType.basename(),labels,serviceAccounts,networkInterfaces[0].accessConfigs)'
ssh aroh-sandbox-1-iap "sudo docker info --format '{{json .Runtimes}}' | grep -c runsc; sudo runsc --version | head -1; sudo ss -ltnp"
```

The first command must show no `serviceAccounts` and no `accessConfigs`.
The second command needs no network. It must count 1 `runsc` runtime, and
`ss` must show no Docker TCP port such as 2375 or 2376.

**Cost, estimate.** The list price is about USD 47 a month. The machine
`n2d-standard-2` is about USD 41, half of the `n2d-standard-4` price in §4.
The disk adds about USD 6. Nobody read this figure from the console. Check it there.

**How to reach it.** Through IAP only, as in §5. The `~/.ssh/config` host is
`aroh-sandbox-1-iap`, with the same lines as `aroh-dev-1-iap` and the
instance name changed. Do not run `setup.sh`, `dev_toolchain.sh` or any
sign-in on this box. It holds no credentials.

**What still waits for the owner.** Each item is a gate of its own:

- the sandbox image (WS43-G2),
- the private link to the production gateway (SBX-G10),
- `sandbox_backend=docker-remote` (SBX-G11),
- BH-3 (WS43-G1),
- every flag flip (SBX-G13).

**Patches.** The box gets its patches through Cloud NAT `aroh-nat` on the
`aroh-sandbox` subnet only. Vijay chose this on task 3912 (answer
`e87c3a0c`), and Ishaan's session made the router and the NAT on 2026-11-25.
To check it: `gcloud compute routers nats describe aroh-nat --router=aroh-router
--region=asia-south1 --project=metorite-513907`. The subnet list must hold
`aroh-sandbox` and nothing else.

### Make the box ready (task 5057)

`scripts/sandbox_box/` holds every change to this box. Each script has the
modes `--print` (the default), `--check` and `--apply`. Run a step from a dev
machine with `push.sh`. It sends the scripts and the image context of the
current commit to a new run dir on the box. It sends no key, no `.env` file
and no token.

A push never changes the files that the firewall drop-in runs.
Only the gated firewall step copies them to `/opt/metorite-sandbox-box/firewall`.

```bash
bash scripts/sandbox_box/push.sh check                 # read-only, every item
bash scripts/sandbox_box/push.sh prune --apply         # no gate
SANDBOX_BOX_GATE_OK=WS43-G2 bash scripts/sandbox_box/push.sh build_image --apply
SANDBOX_BOX_SSH=gcloud bash scripts/sandbox_box/push.sh check   # through IAP, no ssh config
```

| Step | Script | What it does | Gate |
|---|---|---|---|
| Egress firewall | `egress_firewall.sh` | It adds the host rule of `host_firewall.sh` (WS-43g1) and the chain `METORITE-SBX` in `DOCKER-USER`. An egress bridge forwards to no other interface. From `docker0`, the proxy reaches DNS on the metadata server, the door upstream and public addresses. It reaches no private range, and no port 22, 2375 or 2376 of the box. A `docker.service` drop-in applies the rules before dockerd starts and again after. If the rules fail, Docker does not start | WS43-G1, WS43-G4 |
| Image | `build_image.sh` | It builds `Dockerfile.coding-sandbox` as `metorite-sandbox:<commit12>`. A smoke test runs the image under `runsc` with no network. The image id goes to `/etc/metorite-sandbox/image.env` | WS43-G2 |
| Runtime | `docker_daemon.sh` | It sets live-restore, `icc` off and no-new-privileges, and bounds the logs. A smoke test proves that a `runsc` container starts under gVisor. The default runtime stays `runc`, and the broker gives every member container `--runtime runsc` (see below). A probe tests `runsc` under `metorite-sandbox.slice`. Only when the probe passes does every container run under the slice, which caps the sum at 1.8 CPU, 6 GB and 4096 tasks | WS43-G5 |
| Prune | `prune.sh` | An hourly timer removes stopped containers and unused networks after one hour. It also removes unused anonymous volumes and dangling images | none |
| Docker TLS | `docker_tls.sh` | dockerd listens on the unix socket and on `10.40.32.2:2376` only, with `tlsverify`. The script makes the CA and the certs on the box, with mode 0600, and never prints them. `ufw` allows one private source. With `SANDBOX_DOCKER_CLIENT_IFACE=wg-sbx`, the rule also needs that interface | WS43-G1, SBX-G10 |
| WireGuard | `wireguard.sh` | The box end of the link from production (below). It makes the key on the box, writes `wg-sbx` and starts `wg-quick@wg-sbx` | SBX-G10 |
| Compute proof | `prove_compute.sh` | It starts one `compute` container with the flags of the broker, by the image id. It prints five PASS or FAIL lines, then removes the container (below). `--apply` also writes the result to `/etc/metorite-sandbox/compute_proof.env`. `--client` prints the read-only probes for production | WS43-G2 (`--apply` only) |

**The gate guard.** A gated step refuses with exit 3 unless
`SANDBOX_BOX_GATE_OK` names its gate. Set the value only after the owner says
yes to that gate on the task. No grant line opens these gates. Fence:
`tests/unit/test_sandbox_box_scripts.py` (SBX-F34).

**Why the default runtime stays `runc`.** The broker starts one container
without `--runtime`: the egress proxy, which runs our own `egress_proxy.py`
and no member code. The broker joins it to each egress network with
`docker network connect` while it runs. Nobody has proved that gVisor
supports this. The broker gives each member container `--runtime runsc`
(`sandbox_runtime=runsc`), and on `docker-remote` it refuses `runc` outside
dev (SBX-F21, SBX-F26). **Not proven yet, and proven on the box at apply:**
`runsc` under the slice with the systemd cgroup driver.

**The caps of one container** are broker settings, not box settings:
`sandbox_cpus`, `sandbox_memory` and `sandbox_pids_limit`. The `compute`
target has fixed limits in code (1 CPU, 1 GB, 64 pids).

**The route from production (SBX-G10, owner answer `bc0016e4`, 2026-12-04).**
WireGuard from the Hostinger gateway to this box. The box has no external
IP, so the box dials out through Cloud NAT `aroh-nat`. A keepalive of 25 s
keeps the NAT mapping open. No GCP firewall rule is needed.

| End | Script | Tunnel address | Peer allows |
|---|---|---|---|
| Box | `scripts/sandbox_box/wireguard.sh` | `10.77.0.2` | `10.77.0.1/32` only |
| Gateway | `deploy/hostinger/sandbox_wireguard.sh` | `10.77.0.1` | `10.77.0.2/32` and `10.40.32.2/32` |

The gateway listens on UDP 51820 and allows it from one source: the NAT
address of the box (`8.234.108.2`, read 2026-12-04 UTC). That address is
`AUTO_ONLY`, so Google can change it. Then the link stops, and it does not
open. Each end makes its own key in a 0600 file, and `PostUp` loads it, so
no config holds a private key. Only the public keys cross between the ends.

The broker reaches `tcp://10.40.32.2:2376`. On the box, `ufw` allows 2376
only in on `wg-sbx` from `10.77.0.1`. The broker runs on the gateway host,
so its source is the tunnel address. The TLS step records the interface in
`/etc/metorite-sandbox/docker_tls.env`, so a later run keeps the binding. A
tunnel source with no interface refuses.

Each `--check` fails when the last handshake is older than 300 s. A live
link renews it every 120 to 205 s. `push.sh check` runs the tunnel check
too, so it fails until both ends are up. To clear the recorded interface, set
`SANDBOX_DOCKER_CLIENT_IFACE=` (empty) on the next TLS apply.

```bash
# 1 box: make the key, read the public key
SANDBOX_BOX_SSH=gcloud SANDBOX_BOX_GATE_OK=SBX-G10 bash scripts/sandbox_box/push.sh wireguard --keygen
# 2 gateway (root): make its key, add the box peer and the ufw rule
SANDBOX_BOX_GATE_OK=SBX-G10 bash deploy/hostinger/sandbox_wireguard.sh --keygen
SANDBOX_BOX_GATE_OK=SBX-G10 SANDBOX_WG_BOX_PUBKEY=<box key> SANDBOX_WG_BOX_NAT_IP=8.234.108.2 \
  bash deploy/hostinger/sandbox_wireguard.sh --apply
# 3 box: dial the gateway, then TLS on the tunnel
SANDBOX_BOX_SSH=gcloud SANDBOX_BOX_GATE_OK=SBX-G10 SANDBOX_WG_PEER_PUBKEY=<gateway key> \
  SANDBOX_WG_PEER_ENDPOINT=187.127.172.200:51820 bash scripts/sandbox_box/push.sh wireguard --apply
SANDBOX_BOX_SSH=gcloud SANDBOX_BOX_GATE_OK=WS43-G1,SBX-G10 SANDBOX_DOCKER_CLIENT_CIDR=10.77.0.1 \
  SANDBOX_DOCKER_CLIENT_IFACE=wg-sbx bash scripts/sandbox_box/push.sh docker_tls --apply
```

**The compute proof (task 5399, rung 6a′).** `prove_compute.sh --check` runs
on the box, and `push.sh prove_compute --check` sends it there. It starts the
image of `image.env` with the flags that `build_run_argv` gives the `compute`
target. The container has no broker label, so the broker sweep does not
take it. The script prints one line for each item:

| Line | What it proves | What a failure shows |
|---|---|---|
| `PASS (a) gVisor` | The kernel line of `/proc/version` in the container is not the box kernel | A `runc` container shows the box kernel, the same as `uname -r` on the box |
| `PASS (b)` | pandas and duckdb give the sum 1285576 over a generated frame of 1000 rows | The image has no such package, or the sum is wrong |
| `PASS (c)` | A TCP connect to `169.254.169.254:80` and to `1.1.1.1:53` fails | A connect went through |
| `PASS (d)` | A write to `/` fails on a read-only root. A write to `/tmp` works, `/tmp` is a tmpfs, and `docker diff` lists no path | The root is writable, or a write left the tmpfs |
| `PASS (e)` | `docker inspect` shows `runsc`, network `none`, 1 CPU, 1 GiB, no swap, 64 pids, all caps dropped and no-new-privileges. The uid has no passwd entry, and `CapEff` is 0 | A limit is not the compute limit |

The last line is `PASS compute proof on sha256:<id>`. `check.sh` runs the
proof only when `image.env` exists. With no image, `build_image.sh --check`
already fails, so the proof line reads `SKIP` and adds no second failure.

**Production takes the image by its id.** `SANDBOX_IMAGE` on production is
the `SANDBOX_IMAGE=` value of `/etc/metorite-sandbox/image.env` on the box:
`sha256:` and 64 hex digits. Never use the tag `metorite-sandbox:<commit12>`.
The broker refuses a tag (`pinned_image`), because a tag can move to another
image. `prove_compute.sh` refuses an `image.env` with no valid id.

**The order of rung 6a′ on production.** Each step needs the owner's yes
for its gate on the task. The rung needs every gate of `agent_sandbox.md`
§0c: SBX-G9 to SBX-G11, SBX-G13, WS43-G2 and WS43-G5. It also needs the
price answer SBX-G6. The advice is free use, with the daily cap.

On task 3786 the owner waived WS43-G1 (BH-3) for rung 6a′ only (§4.6). The
waiver lets the key to the box sit in the gateway unit. So the rung asks no
separate yes for WS43-G1.

1. Box: `docker_daemon --apply` (WS43-G5), then `build_image --apply`
   (WS43-G2). Then `prove_compute --check` must print five PASS lines.
2. Box: `wireguard --keygen` (SBX-G10). Read the public key of the box.
3. Gateway: `sandbox_wireguard.sh --keygen`, then `--apply` with the box key
   and the NAT address (SBX-G10).
4. Box: `wireguard --apply`, then `docker_tls --apply` with
   `SANDBOX_DOCKER_CLIENT_IFACE=wg-sbx` (SBX-G10). The guard of
   `docker_tls.sh` also wants the id `WS43-G1` in `SANDBOX_BOX_GATE_OK`. For
   rung 6a′ the waiver of task 3786 supplies it. Outside this rung,
   WS43-G1 still needs the owner's yes.
5. Copy `ca.pem`, `cert.pem` and `key.pem` from
   `/root/metorite-sandbox-client` to the gateway by hand. The manifest of
   `scripts/secrets.sh` has no entry for them yet. So follow the rules of
   `docs/secrets_drop.md` without the tool. The owner says yes first,
   because a private key moves to production.
6. Gateway: run the two probes of `prove_compute.sh --client`. `info` must
   list `runsc`.
7. Gateway `.env`: the backend, the host, the cert dir, `runsc`, the image id
   and the `compute:` scope. Then restart `acb-gateway`. The backend is
   SBX-G11. The `compute:<org>` entries in `MAF_CODING_SCOPE` are the SBX-G13
   flip (`agent_sandbox.md` §0c). Get the owner's yes for SBX-G13 before
   this step.
8. Last, `COMPUTE_RUN_ORGS` by SIGHUP (`docs/flag_reload.md`). It is the
   kill switch of the same SBX-G13 flip.

**The org list (owner decision M78SBX-ORGS-1206).** Both lists name each
organization by its id: `<ORG_LIST>`, every current org. `MAF_CODING_SCOPE`
keeps its old entries and gets one `compute:<id>` for each id. Neither list
takes `*`. While `SELF_SERVE_SIGNUP_ENABLED` is true, `*` and `compute:*`
refuse compute for every org (`compute_enabled`). So a new org gets compute
only when an operator adds its id to both lists by hand:

- `scripts/flag_flip.sh COMPUTE_RUN_ORGS --add <id> --task <n>`, with no
  restart,
- a `compute:<id>` entry in `MAF_CODING_SCOPE` in `.env`, then a restart of
  `acb-gateway`.

The owner can change this rule. No length limit applies to either value.

**What these scripts do not do.** They do not set `sandbox_backend` on
production (SBX-G11) or flip a flag (SBX-G13). They also do not copy the
client certs to the broker. The client set waits in
`/root/metorite-sandbox-client` and goes only through `docs/secrets_drop.md`
(owner answer `bc0016e4`, item C).

## 4b. The Cloud SQL test instance `aroh-sql-test` (task 4238)

**Why it is here.** H-448 asks where the production database runs. Before
that choice, AROH-1 tests the whole migration ladder and the R8 suites on
Cloud SQL. The instance holds scratch data only. It never holds a copy of
Metorite data.

**The state on 2026-11-28.** The instance does not exist yet. At 21:38 UTC,
gcloud on the box signed in as `vijay.v@dewin.in`. That account has the Cloud
SQL rights, but not `servicenetworking.services.addPeering`. So the peering
route stops in `preflight`, and the PSC route below needs no new role. The
ask for the peering role stays open as the backup (task 4238).

**Two routes to the private IP.** Both give no public IP.

| Route | Command | What it makes | Role it needs |
|---|---|---|---|
| Private services access | `sql_test.sh create` | the global range `aroh-sql-psa` (`10.41.0.0/16`), the VPC peering, the instance | `servicenetworking.services.addPeering` |
| Private Service Connect (task 4267) | `sql_test.sh --psc create` | the subnet `aroh-sql` (`10.41.0.0/24`), the instance with PSC on, the address and the forwarding rule `aroh-sql-test-psc` (`10.41.0.10`) | compute subnet, address and forwarding-rule rights only |

**Live run, 2026-11-29.** `--psc create` made the subnet, the instance and
the address. The forwarding rule then failed: Google registers each PSC
endpoint in Service Directory, and the account has no
`servicedirectory.namespaces.create` or `servicedirectory.services.create`.
So `--psc preflight` now checks both, and the instance has no endpoint until a
role such as `roles/servicedirectory.editor` exists (task 4238).

`--psc` changes only `preflight` and `create`. The other commands find the
route from the instance. With PSC on, the address is the one of the forwarding
rule. The script connects only when that rule targets the service attachment
of `aroh-sql-test`. A subnet takes no labels, so `aroh-sql` has none. The
address and the rule get `app=aroh,env=test`.

| Setting | Value |
|---|---|
| Engine | PostgreSQL 16, Cloud SQL Enterprise edition |
| Tier | `db-custom-1-3840`: 1 vCPU, 3.75 GB |
| Placement | `asia-south1-a`, zonal (no standby) |
| Disk | 10 GB SSD, automatic increase |
| Network | `aroh-vpc`, private IP only, from the range `aroh-sql-psa` (`10.41.0.0/16`) |
| TLS | `ENCRYPTED_ONLY` |
| Labels | `app=aroh`, `env=test` |
| Protection | deletion protection |
| Databases | `acb_tenant`, `cc_platform`, and the shard pairs `acb_tenant_s1` to `_s4` and `cc_platform_s1` to `_s4` |
| Password of `postgres` | Secret Manager `aroh-sql-test-postgres`. Without Secret Manager rights: `~/lanes/aroh-sql-test.pgpass`, mode 0600 |

**Why this tier.** `db-f1-micro` has 0.6 GB and a shared core. That is too
small for about 760 R8 files. PostgreSQL 16 defaults to Enterprise Plus, and
Enterprise Plus has no custom tier. So the script sets the Enterprise edition.
If the R8 run is too slow, change to `db-custom-2-7680`.

**Cost, estimate.** About USD 0.08 an hour, or USD 2 a day with the disk.
That is about USD 60 a month. The PSC endpoint adds about USD 0.01 an hour,
plus a small charge for each GB. `bash scripts/aroh/sql_test.sh cost` prints
the figure for the tier. Nobody read it from the billing report yet.

**The script.** `scripts/aroh/sql_test.sh` does each step. Its fence is
`tests/unit/test_aroh_sql_test_script.py`.

```bash
bash scripts/aroh/sql_test.sh preflight   # the account and each permission
bash scripts/aroh/sql_test.sh create      # range, peering, instance, databases, password
bash scripts/aroh/sql_test.sh --psc create   # subnet, instance, PSC endpoint, databases, password
bash scripts/aroh/sql_test.sh probe       # role attributes, extensions, max_connections
bash scripts/aroh/sql_test.sh ladder      # both ladders on each database pair
bash scripts/aroh/sql_test.sh r8          # the R8 suites, one shard on each pair
bash scripts/aroh/sql_test.sh summary     # pass, fail and skip counts, and a cause for each failure
```

**The rules that the script keeps:**

- It refuses a name without `aroh-`, a region other than `asia-south1`, a
  network other than `aroh-vpc`, and a range other than `10.41.0.0/16`.
- It creates the instance with no public IP. A run refuses an instance that
  has a public IP.
- A run connects only to a private address in `10.41.0.0/16`. So a run can
  never reach Supabase or Metorite production.
- The password is never in argv, in a DSN or in a log. Cloud SQL gets it in
  a request body file. Secret Manager gets it on stdin. Each client reads it
  through `PGPASSFILE`. The script empties a log that holds it, and stops.
- The ladder uses the repo's own runners: `scripts/apply_migrations.sh`
  with `PG_MODE=local`, and `scripts/apply_customer_console_migrations.sh`.
  The runner of the tenant ladder runs twice. The second pass must apply nothing.
- One R8 run at a time holds `~/lanes/aroh-sql-test.lock`. The run does not
  use an `r8run` slot, because it uses no local scratch database.

**What a run must check first.** The Cloud SQL user `postgres` is in
`cloudsqlsuperuser`. It is not a superuser, and it has no REPLICATION. CI runs
the R8 suites as a superuser.

The SECURITY DEFINER lookups of the ladder (for example migration 230) need
an owner with BYPASSRLS. `probe` reads `rolbypassrls`. Task 4238 records each
failure and its cause.

## 4c. The production box `aroh-prod-1` (task 4257)

> ⚠️ **No SSH to `aroh-prod-1` (task 6362, 2026-12-17).** The box has OS
> Login, and the operator is an account outside the organization of
> `aroh-prod`. So every act on the box goes through the ops channel of
> `deploy/gcp/RELEASE.md` §11, with project rights only: `infra.sh release`,
> `rollback` and `status`. The serial port and the guest attributes carry the
> result. The fallback is `infra.sh redeploy`, which resets the VM. SSH to
> `aroh-prod-1` is no step in any runbook.

> **Moved, 2026-11-30.** Production now lives in its own project, `aroh-prod`.
> The box `aroh-prod-1`, the VPC `aroh-prod-vpc`, Cloud NAT, `aroh-sql-prod`
> (PSC endpoint `10.44.0.10`), the secrets `aroh-prod-*` and the static IP
> `aroh-prod-ip` (`app.`, `api.` and `operator.aroh.si`) are there.
> `deploy/gcp/gcp.prod.conf` holds the names, and `deploy/gcp/README.md` §12 is
> the runbook. The rest of this section describes the OLD box in
> `metorite-513907`, which stays stopped until the new box works.

**Why it is here.** Ishaan decided on 2026-11-28 that `aroh-dev-1` is for
development only. Aroh production runs on its own VM, in its own subnet. Nobody
develops on this box. A script on the dev box deploys to it. The dev box holds
no production secret.

**The state on 2026-11-29.** The box exists and is stopped. `describe` shows
the status `TERMINATED`. It has no service account, so it cannot read a
secret, and it does not deploy. The app does not go live on it until the
Google admin makes `sa-aroh-prod`, and go-live waits for Vijay. Task 4257
records the decision and the evidence of each resource.

| Setting | Value |
|---|---|
| Zone | `asia-south1-a` |
| Machine | `e2-standard-4`: 4 vCPU, 16 GB. Task 4257 names this type. See the cost below |
| OS | Ubuntu 24.04 LTS (image family `ubuntu-2404-lts-amd64`) |
| Disk | `aroh-prod-1`, 100 GB `pd-balanced`, labels `app=aroh`, `env=prod`. It has `autoDelete` true, so a VM delete also deletes it. Only deletion protection keeps it. The dev disk of §4 is different, because it stays when the VM goes |
| Network | `aroh-prod`, internal `10.40.16.2`, an ephemeral external IP. The IP changes at each start |
| Service account | **None**, and no scopes. So no process on the box gets a Google token |
| Startup script | None. `deploy/gcp/startup.sh` reads Secret Manager, so it waits for the account |
| Protection | Shielded VM (secure boot, vTPM, integrity monitoring), deletion protection |
| Labels and tag | `env=prod`, `app=aroh`, tag `prod` |
| SSH keys | Instance metadata only, with `block-project-ssh-keys=TRUE`. The project metadata holds `ssh-keys`, so this block matters |

**The firewall.** Three rules reach the tag `prod` (§3):

- `aroh-vpc-allow-iap-ssh-prod` lets in TCP 22 from Google IAP only.
- `aroh-vpc-allow-web-prod` lets in TCP 80 and 443 from `0.0.0.0/0`. That
  source also holds every internal range of `aroh-vpc`.
- So `aroh-vpc-deny-internal-to-prod` stops all traffic from the other Aroh
  ranges first. Its priority is 900, and the two allow rules have 1000.

As a result, `aroh-dev`, `aroh-sandbox`, `aroh-test` and `aroh-sql` reach no port of
the prod box on its internal address. The sandbox runs code that we do not
trust, so this rule is load-bearing.

Any internet host can open the public web address of the box on TCP 80 and
443. The dev box, the sandbox box (through `aroh-nat`) and the test box can
too. On the public path, the implied deny of GCP closes every other port. TCP
22 opens from Google IAP only. On the internal path, the deny rule closes every
port. The `startup.sh` deploy model needs no network path from the dev box,
because `infra.sh redeploy` acts through the Compute API.

A later door from the sandbox to a gateway on this box
(`project-docs/specs/agent_sandbox.md` §4.6) needs its own allow rule. Give it
a priority number below 900. Then GCP applies it before the deny rule. The
rule takes only the address of the sandbox box and the one port of the door.

**Re-check it:**

```bash
gcloud compute instances describe aroh-prod-1 --project=metorite-513907 --zone=asia-south1-a \
  --format='yaml(status,machineType.basename(),labels,tags.items,serviceAccounts,deletionProtection,shieldedInstanceConfig,metadata.items,networkInterfaces[0].networkIP)'
gcloud compute firewall-rules list --project=metorite-513907 --filter='network:aroh-vpc' \
  --format='table(name,priority,sourceRanges.list(),allowed[].map().firewall_rule().list(),denied[].map().firewall_rule().list(),targetTags.list(),targetServiceAccounts.list())'
```

The first command passes when all of these hold:

- It shows no `serviceAccounts`.
- `deletionProtection` is true, and the three Shielded VM settings are true.
- `metadata.items` holds only `block-project-ssh-keys` with the value `TRUE`.
  It holds no `startup-script` and no `ssh-keys`.

The second command lists every rule of the network. It passes when exactly
three rows name the tag `prod`, as above, and no row has an empty target. A
rule with no target reaches every VM.

**Start and stop it.** `gcloud compute instances start aroh-prod-1
--zone=asia-south1-a --project=metorite-513907`, and `stop` with the same
flags. A stop keeps the disk and deletes nothing.

**Cost, from the Mumbai prices of `docs/aroh_gcp_plan.md` §2.4.** Running, the
machine costs about USD 117.5 a month, and the disk adds about USD 12. That is
about USD 130 a month. Stopped, the box pays for the disk only.

In Mumbai, E2 costs more than N2D. `n2d-standard-4` has the same 4 vCPU and
16 GB for about USD 81.42 a month. A resize to it while the box is stopped is a choice for
Ishaan, because task 4257 names `e2-standard-4`.

**What waits, each with its owner.**

| # | Item | Owner |
|---|---|---|
| P1 | The service account `sa-aroh-prod`. Task 4257 holds its role list. It is the shape of the ask in `docs/aroh_gcp_plan.md` §7.4, items 1 and 2, but on the production buckets. It is a separate account from the test account (`sa-aroh-app` in §7.4, `sa-aroh-app-test` live), so that a test identity never reads a production secret | The Google admin. Ishaan asks |
| P2 | Preferred: a separate GCP project for production, so that the dev box login cannot reach it | The Google admin. Ishaan asks |
| P3 | The production Cloud SQL instance, private IP only, reachable from `aroh-prod`. It is never the test instance of §4b | A later slice, after H-448 |
| P4 | A production config for `deploy/gcp/infra.sh` (`gcp.prod.conf`) | AROH-7, after the `aroh-test` change of task 4239 merges |
| P5 | Go-live. **Open since 2026-12-10 (D269):** Aroh may go live at once, with no slot. `deploy/gcp/README.md` §12a holds the steps | Nobody |

## 5. How to reach the box

**Through Tailscale.** The box is on the tailnet as `aroh-dev-1`
(`100.64.118.14`), on the account of the home server. A direct link can
need 10 to 15 pings to form, so use `tailscale ping --c 15`. From a tailnet
machine:
`ssh dev@aroh-dev-1` and `ssh acb@aroh-dev-1`.

**Through Google IAP**, from a machine that is not on the tailnet. Use plain
`ssh` with an IAP tunnel. Put this in `~/.ssh/config`:

```
Host aroh-dev-1-iap
  HostName aroh-dev-1
  User dev
  IdentityFile ~/.ssh/google_compute_engine
  ProxyCommand gcloud compute start-iap-tunnel aroh-dev-1 22 --listen-on-stdin --zone=asia-south1-a --project=metorite-513907 --verbosity=warning
```

Then run `ssh aroh-dev-1-iap`. Your account needs the IAP role (H-446).
Put your public key in the **instance** metadata of `aroh-dev-1`, not in the
project metadata.

⚠️ **Do not use `gcloud compute ssh` for this box.** On each run it writes
your key to the project-wide metadata, so the key opens every VM in the
project. Task 3899 moved such a key to the instance metadata.

## 6. Setting up the box

`scripts/home_server/setup.sh` sets up the box. Its header says how. Run it
with two settings, because its defaults fit the home server:

```bash
BOX_NAME=aroh-dev-1 SETUP_NO_SIGNIN=1 bash setup.sh
```

**Three traps in that script on this box:**

1. **The name.** `BOX_NAME` defaults to `metorite-home`. Without the setting,
   the box takes the home server's name on the tailnet.
2. **The firewall.** Its `ufw` step allows SSH from private ranges and
   Tailscale only. A Google Cloud VM sees SSH from IAP and from the office
   as public addresses. The box already holds `ufw` rules for both, added
   before the script. Keep the IAP rule. The office rule is gone (2026-11-22).
3. **The keys.** It trusts the keys of `github.com/vjvarada.keys`. Add the key
   of each other person who needs `dev` or `acb`.

Then run `dev_toolchain.sh` and `dev_verify.sh` as `dev`. Sign in to Claude,
GitHub and the Metorite MCP as `dev` (`docs/home_box.md` §5).

## 7. Vertex AI: what works, measured 2026-11-19

| Model or route | Result |
|---|---|
| `gemini-4-argon`, `gemini-4-hydrogen`, `gemini-3.1-pro-preview`, `gemini-3.8-flash` | work, location `global` |
| `gemini-4-carbon` | refused: "Access requires an eligible paid billing account in a supported region" |
| Claude models (`claude-opus-5-5` and others) | listed, but "not found or your project does not have access". An admin must enable them in Model Garden. |
| The Gemini API key on the PC | free tier. Gemini Pro and Gemini 4 have zero quota on it. |

**Endpoints.** Both forms work with a Google OAuth token:

- native: `https://aiplatform.googleapis.com/v1/projects/metorite-513907/locations/global/publishers/google/models/<model>:generateContent`
- OpenAI shape: `https://aiplatform.googleapis.com/v1/projects/metorite-513907/locations/global/endpoints/openapi/chat/completions`, with model `google/<model>`

**A fixed API key does not work on Vertex.** The OpenAI endpoint answers 401,
"Expected OAuth 2 access token". So the AI Router signs each Vertex call with
a Google identity (§7a).

**LiteLLM reaches Vertex** as `vertex_ai/<model>`, with `vertex_project` and
`vertex_location`, when the `google-auth` package is present.

**Trap: zsh changes `$m:generateContent`.** In zsh, `$var:g...` and
`$var:r...` are modifiers, so the URL breaks and Google answers with an HTML
404. Write `${m}:generateContent`, or run the loop under bash.

## 7a. The AI Router and Vertex (AROH-4, task 4241)

The AI Router can call Gemini on Vertex with the identity of the machine. The
code is `customer_console/vertex_identity.py`. The fence is
`tests/unit/test_router_vertex_identity.py`. One live call ran on 2026-11-29
from `aroh-dev-1`, through the Router seam (task 4241). It did not use the
HTTP door `/v1`, a tier or billing.

**The setting.** Set it in the environment of the Console unit, then restart
the unit. Metorite sets neither line, so Metorite does not change.

| Variable | Value for aroh | When it is not set |
|---|---|---|
| `CUSTOMER_CONSOLE_VERTEX_PROJECT` | `metorite-513907` | Vertex is off |
| `CUSTOMER_CONSOLE_VERTEX_LOCATION` | `global` | `global` |

**The identity.** `google-auth` reads Application Default Credentials. On a
Google Cloud VM that is the attached service account. On a dev box it is the
account of `gcloud auth application-default login`. Make no key file. The
organization blocks key files (§2).

⚠️ **Advisory, with no test.** The Router refuses a key file that a setting
names. It does not read the gcloud ADC file. If that file holds a service
account key, `google-auth` signs with the key, and Vertex still runs.

**The token comes first.** litellm keeps one token cache for the process. Its
async refresh holds a lock that works on one event loop only. The Console
calls from many loops, so that lock failed or hung under load. The Router
now gets the token on a thread before each Vertex call, with a thread lock.
Then litellm finds a fresh token and takes no lock. If no token comes, the
Router skips the step, and the chain tries the next one.

**The token step has a deadline of 10 seconds** (task 4376). One thread at a
time refreshes the token. A call that waits longer than the deadline skips
the step. The token step uses a pool of 4 threads. So a token source that
hangs holds 4 threads at most, not one thread for each call.

**Settings that stop Vertex.** Set none of these in the Console unit. Each one
names a key file or sends the token to another host. While one is set, the
Router skips each Vertex step.

- `VERTEXAI_CREDENTIALS`, `VERTEX_CREDENTIALS`,
  `GOOGLE_APPLICATION_CREDENTIALS`
- `VERTEXAI_API_BASE`, `VERTEX_API_BASE`

The service account of the VM needs the role `roles/aiplatform.user`. We
cannot give a role to a service account (§2), so the admin must give it.

**What it serves.** Chat on a `vertex_ai/gemini-<name>` model, and nothing
else. Speech, transcription, pictures, embeddings and partner models such as
Claude do not run on Vertex here. The Router skips such a step, and the chain
tries the next one.

**What the setting changes.**

- The Router needs no stored key for `vertex_ai`. It ignores a platform row.
- An organization with a live `vertex_ai` row of its own chose to pay Google
  itself. The Router skips the Vertex steps for it, so its calls never bill
  our project. One warning names the vendor and the organization id. When no
  other step is left, the 503 says that the organization's own key causes
  the skip (task 4376).
- The Router drops `api_key` and `api_base`, so the token goes to Google only.
- The catalog health view counts `vertex_ai` as a vendor that can serve.
- The usage of a Vertex call bills as a platform key does.

**What the operator console shows** (AROH-4c, task 4812, built). While the
setting is off, the console and the Console API send the same bytes as before.

- `GET /catalog/models` and `GET /providers/credentials` add
  `machine_identity_vendors`. The console counts each vendor in it as armed.
  So a Vertex step on `/tiers` and on the Home rail is not "no key
  installed". The declare form does not warn, and Providers names the
  identity.
- The offer list on `/models` adds the Vertex feed rows that
  `vertex_identity.serves` passes. That is chat on `vertex_ai/gemini-*` only.
  litellm files most GA models under `vertex_ai-language-models`, so the
  read maps each such row to its `vertex_ai/` id.
- `GET /providers/health` adds a `vertex_ai` row. When Google refuses the
  identity, the token step counts as a 401 refusal. The row then reads
  `refusing`, and the banner names the identity and the service account. Any
  other token fault, for example a deadline, counts as a 503.
- After a failed token step, the walk skips the other Vertex steps.
- Fences: `test_customer_console_vendor_feed.py`,
  `test_customer_console_provider_health.py`, `test_provider_balance.py`,
  `test_router_vertex_identity.py` and `src/lib/machineIdentity.test.ts`.

**What a Vertex request holds.** All tenants share one machine identity. So
the Router builds each request again from a short list of fields. It drops
every other field, for example `cache_control` and `thinking_blocks`. A
request that breaks a rule below is refused.

- A picture, file or audio part holds inline base64 data only. A `gs://`
  link, a web link or a file id is refused.
- A tool is a plain function. A Vertex built-in tool, such as search or URL
  context, is refused.
- The Router builds each JSON schema again, in a tool and in
  `response_format`, from a closed list of keywords. Each kept value is a
  schema, a map of names to schemas, a scalar or a list of scalars.
  The Router drops every other keyword, for example `default`, `examples`,
  `discriminator` and `dependencies`. It also drops a value of the wrong
  shape. A `$ref` is `#`, a plain anchor such as `#Item`, or a JSON pointer
  of plain segments such as `#/$defs/Item`. So it points inside the schema.
  The Router refuses any other `$ref`, and a schema deeper than 64 levels.
- `stop` is text or a list of text. `tool_choice` is `auto`, `none`,
  `required` or one function by name. The Router refuses another value.
- `response_format` keeps `type`, `response_schema` and `json_schema.schema`
  only. These are the keys that litellm reads for Vertex.
- Plain text that mentions a link passes.
- `presence_penalty`, `frequency_penalty` and `logit_bias` do not reach
  Vertex.

**A refusal skips the Vertex steps only.** The chain tries the next step of
another vendor. When no such step is left, the caller gets HTTP 400. The
answer names the rule, for example "Vertex does not take this request: only
function tools are allowed". The rule is our text and quotes nothing from the
request. Every other 400 still says "upstream provider error".

To add a field or a model family, an engineer must change the list and its
test. Treat that change as HIGH.

**To serve a model**, an operator declares it in the operator console, gives
it a price, and binds it to a tier. Do those steps before the first call.

**Not done yet.**

- The operator console Tiers page still shows "no key installed" for a Vertex
  step.
- The model picker offers no Vertex model, so the operator types its id.
- Provider health shows no Vertex outage.
- Catalog health shows a Vertex step as working for every task. The Router
  serves chat only, so do not bind Vertex to another task.
- ⚠️ The gateway has a direct litellm arm for a dev box. `google-auth` lets
  that arm sign a `vertex_ai` model too, and that call skips this allow list.

## 7b. Metorite parity of the flags (task 6346)

Aroh production runs the code of Metorite and copies the flags of Metorite
production. `deploy/gcp/parity/` holds the overlays, and
`scripts/aroh_parity_snapshot.py` makes them from a dry-run snapshot.
`deploy/gcp/README.md` §5c owns the keys, the merge, the guard and the steps.
Jev decide has its own key, `aroh-decide`. Turn it on only after the operator
console binds `tier-decide`. A Gemini vendor for decide is task 6347.

## 7c. Microsoft sign-in needs a verified domain (task 6349)

Microsoft sign-in takes any Entra directory, so the `email` claim alone does
not prove who signs in. The switch `aroh-microsoft-verified-domain` makes the
app refuse a token without `xms_edov: true`. It is off by default. Before you
turn it on, add the optional claim `xms_edov` to the Entra app, and set
`removeUnverifiedEmailClaim` to `true` through Microsoft Graph.
`deploy/gcp/README.md` §5d owns the steps.

## 7d. The Aroh model map (task 6392)

The tier map of Aroh lives in the database of the Aroh Console, in the
table `tier_binding`. No file in this repo holds it, and no deploy writes
it. An operator admin binds a tier on `operator.aroh.si` → **Tiers**. When
`OPERATOR_ELEVATION_REQUIRED` is on, the bind also needs an elevation
(`operator_roles.py`, `POST /catalog/bindings`). Metorite has its own Console and its own
map, so a bind on Aroh does not change Metorite.

**Vendor keys.** The Console reads a vendor key only from
`operator.aroh.si` → **Providers**, and keeps it encrypted in its own
database. Secret Manager holds no vendor key, because no reader takes one
from there. So a new vendor needs no new secret name and no render change.

**A backup from another vendor (item 11).** A tier holds a chain of up to
three models (`MAX_CHAIN_ATTEMPTS`). The Router tries the steps in order and
stops at the first step that answers. It drops a step whose vendor has no
key, so a Claude step is safe before the Anthropic key is on Providers.
The proposed chains of the task `chat`:

| Tier | Chain |
|---|---|
| `tier-balanced` | `gemini/gemini-4-hydrogen` → `anthropic/claude-sonnet-5-5` → `gemini/gemini-3.8-flash` |
| `tier-powerful` | `gemini/gemini-4-hydrogen` → `anthropic/claude-sonnet-5-5` → `gemini/gemini-3.8-flash` |
| `tier-fast` | the Gemini model of item 10 → `anthropic/claude-haiku-5-5` |

The code catalog lists the Claude ids and `gemini/gemini-3.5-flash-lite`.
It does not list `gemini/gemini-4-hydrogen` or `gemini/gemini-3.8-flash`, so
read their exact ids on `operator.aroh.si` → **Catalog** before the bind.

⚠️ The window of a tier is the smallest window over its chain
(`router.tier_windows`). A Claude step with a smaller window than Hydrogen
makes the gateway budget each prompt of that tier to the Claude window.

**Flash-Lite on `tier-fast` (item 10).** The "what kind?" classifier
(`acb_skills.tier_policy.SYSTEM_ONE_TIER`) runs on `tier-fast`, and no
setting moves it. The email rule picks (the labels) run on `tier-fast` too,
except when the decide mode is `on`: then Jev answers on `tier-decide`
(`email/automation/engine.py`). So a change of `tier-fast` moves every
`tier-fast` job of Aroh. These jobs include the email brief, the insights,
the draft plan and the task capture from mail.

The gate is the eval arm `e_fastlite` of task 6393: the Aroh map with only `tier-fast`
on `gemini/gemini-3.5-flash-lite`. Change the map only when that arm shows
no drop in right answers and no rise in classifier timeouts or errors.

The arm ran on 2026-12-17 and 18 (103 questions, 3 rounds), against arm
`a_aroh`, on the same code and the same router settings:

| Measure | `a_aroh` (3.8 Flash) | `e_fastlite` (Flash-Lite) |
|---|---|---|
| Classifier timeouts | 45 | 1 |
| Classifier unavailable | 7 | 0 |
| Classifier latency, median | 2157 ms | 689 ms |
| Right answers, strict | 236 | 237 |
| Right answers, without `no_email_delegation` | 280 | 277 |
| Turn time, p90 | 57.0 s | 51.0 s |
| Runaways | 36 | 30 |
| Calls for each right answer | 7.69 | 7.42 |
| Cost | USD 37.53 | USD 33.25 |

The first kind differs on 18 of 309 turns. On 17 of them, `a_aroh` timed out
and `e_fastlite` answered. The classifier gate passes, and the strict count
of right answers shows no drop. The count without `no_email_delegation` is 3
lower (1.1 %), inside the spread of the rounds (`a_aroh` 95, 93 and 92).

**Check after a bind.** `operator.aroh.si` → **Tiers** shows the chain, and
**Catalog health** shows each step. Report the bind on task 6392 with the
chain and the time.

## 8. The coding eval of 2026-11-18 and 19

The eval replayed four merged PRs: #2490, #2349, #2561 and #2566. Each tool got
the PR text and its test files. Each tool could read and edit files only.

| Tool and model | Passed | Total time |
|---|---|---|
| Claude Code, Opus 5.5 (Max 20x plan) | 4 of 4 | about 8 min |
| Gemini CLI 0.67.0, `gemini-3.1-pro-preview` (Vertex) | 4 of 4 | about 29 min |
| Gemini CLI 0.67.0, `gemini-4-argon` (Vertex) | 2 of 4 | about 39 min |

Argon left a constant out on #2349 and hit the 25-minute limit on #2561. It
recorded no thinking tokens on three tasks, so its settings may need work.
Four tasks show a direction only. Gemini CLI stands in for the Antigravity
IDE. The Antigravity SDK (`google-antigravity` 0.1.23 on PyPI) supports
Vertex and an OpenAI-compatible agent config, and nobody has tested it here.

## 9. Open decisions

Each one has a HANDOFF entry with the recommendation.

**The plan to run Aroh here** is `docs/aroh_gcp_plan.md` (task 4237). It holds
the cost per month, the Supabase ties, the Cloud SQL fit, sign-in, mail, the
IAM blockers and the region.

- **The production database** (H-448). Recommendation: Cloud SQL, apart from
  the app box, as Supabase is today. First test the migration ladder and RLS
  on a small instance.
- **The production region.** The tenant database is in Supabase Tokyo
  (`ap-northeast-1`), and the app box is in Mumbai. Choose the app box's
  region together with the database.
- **The sandbox box.** It is built (§4a). The owner approved it on task 3912
  on 2026-11-23, and that approval replaces "only when production moves here".
  The patch route is Cloud NAT `aroh-nat` on `aroh-sandbox` only, chosen on
  2026-11-25 (§4a).
- **The first live Vertex call.** It ran on 2026-11-29 (§7a, task 4241).
  A check through the HTTP door `/v1` on the Aroh stack is task 4376.
