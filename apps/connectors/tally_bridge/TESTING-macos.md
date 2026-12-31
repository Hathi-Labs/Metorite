# Test the connector on macOS

<!-- ste-tier: strict -->

**What this page owns:** the steps for a tester who installs the connector on a Mac. The steps cover the download, the install, the pairing, the three-number check and the removal. Task 5632, under task 5626.

**The build is unsigned.** Apple did not notarize it. Use it for tests only. Do not copy it to a public place.

---

## 1. What you need

- A Mac with Apple silicon (arm64), signed in as a normal user who can approve an install.
- A GitHub account that can run the workflow `tally-bridge-installer.yml`, and the `gh` tool if you use the command line.
- A Business Central server that this Mac reaches over the network, and a sign-in for it. The macOS build uses the sign-in mode `basic` only.
- A Metorite admin of the test org. This person approves the pairing.
- A password manager. Copy each token and each key into it. Never put one in chat, in email or on a task.

Tally runs on Windows only. The macOS build does not offer the Tally kind.

## 2. Get the build

1. On GitHub, open the Actions tab. Open the workflow `tally-bridge-installer`.
2. Click **Run workflow** on `main`. Set the brand to `aroh`. Click **Run workflow** again.
3. Or run this command: `gh workflow run tally-bridge-installer.yml -f brand=aroh`.
4. Wait for the run to pass. Note the run id.
5. Download the package: `gh run download <run id> -n connector-macos`.
6. Download the sums: `gh run download <run id> -n connector-checksums`.
7. The package is `ArohConnector-<version>-arm64.pkg`. Its sum file ends in `.sha256`.
8. Get the SHA-256 of the file in Terminal: `shasum -a 256 ArohConnector-<version>-arm64.pkg`.
9. Compare the hash with the `.sha256` file and with the line in `SHA256SUMS.txt`. They must be the same.
10. If a hash differs, stop. Do not install. Report it (section 9).

A run artifact lives for 7 days. After that, start a new run.

## 3. Install past the unsigned warning

1. Double-click the `.pkg` file. macOS Gatekeeper blocks it, because nobody signed it.
2. Click **Done** on the block message. Do not move the file to the bin.
3. Open **System Settings › Privacy & Security**. Scroll to the Security section.
4. Find the line about the blocked package. Click **Open Anyway**. Enter your password.
5. Open the `.pkg` again. Click **Open**. Follow the installer.
6. The installer puts the app `Aroh Connector.app` in `/Applications`. It then runs `apply-macos` as you, never as root.
7. `apply-macos` loads a LaunchAgent named `com.aroh.connector`. It then opens the setup page in your browser.

## 4. Open the setup page

1. If the page did not open, run this command in Terminal as yourself, with no `sudo`: `"/Applications/Aroh Connector.app/Contents/MacOS/tally_bridge" setup-link --macos`.
2. Open the address that the command prints. The address has a key in it. Do not share the address.
3. Check that the program runs. In Terminal, run `curl http://127.0.0.1:8765/health`.
4. The program keeps its data in your account, under `~/Library/Application Support`. It keeps its key in your login Keychain. If macOS asks to use the Keychain, click **Allow**.

## 5. Choose the kind

1. On the first page, click **Get started**.
2. Pick Business Central (on-premises). The macOS build offers no other kind.
3. Enter the server details. Choose the sign-in mode `basic`. Enter the Business Central user name and the web service access key. Copy the key from a password manager.
4. Press **Test connection**. Tick the companies that the tester may read.

The setup page of `main` has the Business Central form. It asks for these fields:

- **Server name**.
- **Port**. The usual port is 7048.
- **Server instance**.
- **Certificate**.
- **Sign-in mode**.
- **User name**.
- **Web service access key**.

If the page does not offer Business Central, the setting `BC_ENABLED` is off. Report it, and ask the lead of task 5626 how to turn it on for the macOS build. Report any other words that differ from this page.

## 6. Pair

1. The setup page shows a short code, such as `ABCD-1234`. The code works once. It ends in 10 minutes.
2. The Metorite admin opens Metorite. The admin goes to **Admin › Integrations**. The admin opens the **Add** menu and clicks **Pair a local connector**. The admin needs the `integrations:manage` permission. The item shows only when the link flag is on for the organization. If it does not show, report it on task 5626.
3. The admin types the code in **Code from the program**. Case and the dash do not matter. The admin clicks **Look up**.
4. The admin checks the machine name, the kind and the version. The admin gives the connector a name. The admin picks who can use it.
5. The admin ticks the data notice. The admin clicks **Approve**.
6. The setup page then shows "Connected" and a company name. Type that name. Click **Yes, that is us**.
7. Do not post the code on a task or in chat. Give it to the admin in person or by a private call.

## 7. The three-number check

Each number from the connector must equal the number on the Business Central client screen. Check these three numbers.

1. The trial balance: the debit total and the credit total.
2. The balance of one bank account.
3. The total of the receivables.

Open the Business Central client for each number.

Ask the connector for the same number, as of the same date. The `main` build has twelve read tools for Business Central. Their names start with `bc_`. Use `bc_balance_at_date` for all three numbers.

1. For the trial balance, send only the `date`. The answer lists each account with `balance_debit` and `balance_credit`. Add each column. If the answer has `more` true, the list is cut. Report it.
2. For the bank balance, send the `date` and the `account` number of the bank account.
3. For the receivables, send the `date` and the `account` number of the receivables account.

The tool `bc_companies` lists the companies that you may read. Compare each number with the Business Central client to the last digit.

For the Tally check on Windows, see [TESTING-windows.md](TESTING-windows.md) and [CHECK.md](CHECK.md).

## 8. Remove the program

1. Open Terminal as yourself, with no `sudo`.
2. Run `bash "/Applications/Aroh Connector.app/Contents/Resources/uninstall.sh"`.
3. The script runs `uninstall-macos`. That command unloads the LaunchAgent and removes the plist, the Keychain item, the data folder and the local copy.
4. The script then removes the app. It asks for your password.
5. To run only the first part, run `"/Applications/Aroh Connector.app/Contents/MacOS/tally_bridge" uninstall-macos`.
6. In Metorite, the admin opens **Admin › Integrations** and clicks **Disconnect** on the row of the connector.

## 9. What to report on task 5626

Write one comment on task 5626. Put no token, no key and no code in it.

- The date, the macOS version and the build (`<version>`, the run id).
- Each hash check: passed or failed.
- The Gatekeeper steps: did they match this page?
- The three numbers from the connector and from the Business Central screens, and whether they are the same.
- Each step that failed, with the words that you saw.
