# Test the connector on Windows

<!-- ste-tier: strict -->

**What this page owns:** the steps for a tester who installs the connector on a Windows PC. The steps cover the download, the install, the pairing, the three-number check and the removal. Task 5632, under task 5626.

**The build is unsigned.** Nobody signed it. Use it for tests only. Do not copy it to a public place.

---

## 1. What you need

- A Windows 10 or 11 PC where you are an administrator.
- A GitHub account that can run the workflow `tally-bridge-installer.yml`, and the `gh` tool if you use the command line.
- For the Tally kind: TallyPrime 7.1 on this PC, with one company open.
- For the Business Central kind: a Business Central server that this PC reaches over the network, and a sign-in for it.
- A Metorite admin of the test org. This person approves the pairing.
- A password manager. Copy each token and each key into it. Never put one in chat, in email or on a task.

## 2. Get the build

1. On GitHub, open the Actions tab. Open the workflow `tally-bridge-installer`.
2. Click **Run workflow** on `main`. Set the brand to `aroh`. Click **Run workflow** again.
3. Or run this command: `gh workflow run tally-bridge-installer.yml -f brand=aroh`.
4. Wait for the run to pass. Note the run id.
5. Download the installer: `gh run download <run id> -n connector-windows`.
6. Download the sums: `gh run download <run id> -n connector-checksums`.
7. The installer is `ArohConnectorSetup-<version>.exe`. Its sum file ends in `.sha256`.
8. Get the SHA-256 of the file in PowerShell: `Get-FileHash -Algorithm SHA256 .\ArohConnectorSetup-<version>.exe`.
9. Compare the hash with the `.sha256` file and with the line in `SHA256SUMS.txt`. They must be the same.
10. If a hash differs, stop. Do not install. Report it (section 9).

A run artifact lives for 7 days. After that, start a new run.

## 3. Install past the unsigned warning

1. Right-click the installer. Click **Run as administrator**.
2. Windows SmartScreen shows a warning. Click **More info**. Then click **Run anyway**.
3. Follow the installer. It installs the program in `C:\Program Files\Tally Bridge`.
4. The installer starts the service `TallyBridge`. It then opens the setup page in your browser.

## 4. Open the setup page

1. If the page did not open, run this command in an administrator PowerShell: `& "C:\Program Files\Tally Bridge\tally_bridge.exe" setup-link --windows`.
2. Open the address that the command prints. The address has a key in it. Do not share the address.
3. Check that the program runs. In PowerShell, run `Invoke-RestMethod http://127.0.0.1:8765/health`.

## 5. Choose the kind

1. On the first page, click **Get started**.
2. For the Tally kind, open TallyPrime first. Set it up as `CHECK.md` section 2 says.
3. Type the domain of your work email on the next page. Wait for "TallyPrime found". Tick the company that you test.
4. For the Business Central kind, turn the kind on first. A release build has it off. Add `"BC_ENABLED": "true"` to `%ProgramData%\TallyBridge\settings.json`. Restart the service. Open the setup page again.
5. On the page **What does this computer connect?**, pick **Business Central (on-premises)**. Click **Continue**. If the page does not offer this kind, the setting is still off. Report it.
6. On the page **Your Business Central server**, fill in these fields:
   - **Server name**.
   - **Port**. The page shows 7048, the usual port. Ask your Business Central admin to confirm it.
   - **Server instance**.
   - **Certificate**. If the server certificate is not trusted, the page shows its SHA-256 fingerprint. Compare it with the Business Central admin. Click **Trust this certificate** only if they match.
   - **Sign-in mode**: **BC user and key (recommended)** or **Windows domain user**.
   - The **User name**, and the **Web service access key** or the password. Copy the key from the password manager.
7. Press **Test connection**. Wait for "Connected to Business Central".
8. Tick the companies that the tester may read.

## 6. Pair

1. The setup page shows a short code, such as `ABCD-1234`. The code works once. It ends in 10 minutes.
2. The Metorite admin opens Metorite. The admin goes to **Admin › Integrations**. The admin opens the **Add** menu and clicks **Pair a local connector**. The admin needs the `integrations:manage` permission. The item shows only when the link flag is on for the organization. If it does not show, report it on task 5626.
3. The admin types the code in **Code from the program**. Case and the dash do not matter. The admin clicks **Look up**.
4. The admin checks the machine name, the kind and the version. The admin gives the connector a name. The admin picks who can use it.
5. The admin ticks the data notice. The admin clicks **Approve**.
6. The setup page then shows "Connected" and a company name. Type that name. Click **Yes, that is us**.
7. Do not post the code on a task or in chat. Give it to the admin in person or by a private call.

## 7. The three-number check

Each number from the connector must equal the number on the screen of the source system. The rule is the same for both kinds.

**Tally:** follow `CHECK.md`. It checks the trial balance, one bank ledger and the receivables. See [CHECK.md](CHECK.md).

**Business Central:** check these three numbers.

1. The trial balance: the debit total and the credit total.
2. The balance of one bank account.
3. The total of the receivables.

Open the Business Central client for each number.

Ask the connector for the same number, as of the same date. The `main` build has twelve read tools for Business Central. Their names start with `bc_`. Use `bc_balance_at_date` for all three numbers.

1. For the trial balance, send only the `date`. The answer lists each account with `balance_debit` and `balance_credit`. Add each column. If the answer has `more` true, the list is cut. Report it.
2. For the bank balance, send the `date` and the `account` number of the bank account.
3. For the receivables, send the `date` and the `account` number of the receivables account.

The tool `bc_companies` lists the companies that you may read. Compare each number with the Business Central client to the last digit.

## 8. Remove the program

1. Open **Settings › Apps**. Find **Tally Bridge**. Click **Uninstall**.
2. The uninstall removes the service, the firewall rule, the stored hashes and the local copy.
3. In Metorite, the admin opens **Admin › Integrations** and clicks **Disconnect** on the row of the connector.

## 9. What to report on task 5626

Write one comment on task 5626. Put no token, no key and no code in it.

- The date, the Windows version and the build (`<version>`, the run id).
- The kind that you tested: Tally or Business Central.
- Each hash check: passed or failed.
- The SmartScreen steps: did they match this page?
- The three numbers from the connector and from the source screen, and whether they are the same.
- Each step that failed, with the words that you saw.
