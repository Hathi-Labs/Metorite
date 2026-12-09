# The three-number check on the finance PC

<!-- ste-tier: strict -->

**What this page owns:** the steps that prove the bridge reads the same three
numbers as TallyPrime on a real office PC. The three numbers are the trial
balance, one bank ledger and the receivables. Task 5221, under TLY-1 (task
3656).

**Machine:** the finance PC, Windows 10 or 11, TallyPrime 7.1.

**The rule:** each number from the bridge must equal the number on the
TallyPrime screen, to the paisa, with the same Dr or Cr side.

The full test of the connector by a person is in `TESTING-windows.md`. On a
Mac, use `TESTING-macos.md`.

---

## 1. Get the installer

1. On GitHub, open the Actions tab, then the workflow `tally-bridge-installer`.
   Click **Run workflow** on `main`, with the brand `aroh`.
   Or run `gh workflow run tally-bridge-installer.yml -f brand=aroh`.
2. When the run passes, download the Windows artifact:
   `gh run download <run id> -n connector-windows`.
3. Compare the SHA-256 of the exe with the `.sha256` file and with the run
   summary. On Windows, run `Get-FileHash -Algorithm SHA256 .\ArohConnectorSetup-<version>.exe`.
4. Copy the exe to the finance PC by a private path, such as a USB drive.
   Do not put it on a public site. Nobody signed this build.

## 2. Install and run the bridge

1. Open TallyPrime. Open the company that you check.
2. In TallyPrime, go to **F1 Help › Settings › Connectivity › Client/Server
   Configuration**. Set **TallyPrime acts as** to **Server** or **Both**, and
   the port to **9000**. Restart TallyPrime if it asks.
3. Run the installer as an administrator. Windows SmartScreen warns about an
   unsigned program. Click **More info**, then **Run anyway**.
4. The installer starts the service `TallyBridge` and opens the setup page.
   If the page does not open, run this in an administrator PowerShell. Then
   open the address that it prints.

   ```powershell
   & "C:\Program Files\Tally Bridge\tally_bridge.exe" setup-link --windows
   ```

5. On the setup page, click **Get started**. Wait for "TallyPrime found".
6. Tick the company that you check. Click **Continue**.
7. On **Connect to Metorite**, click **Make a new access token**. Copy the
   token into a password manager now. The page shows it only once.
8. Check that the bridge answers. The answer must hold `"tally":"up"`.

   ```powershell
   Invoke-RestMethod http://127.0.0.1:8765/health
   ```

## 3. Call the tools from PowerShell

Open a normal PowerShell window on the finance PC. Paste this block once. It
asks for the token, and it keeps the token only in this window.

```powershell
$Token = Read-Host "Paste the read token"
function Call-Bridge([string]$Name, [hashtable]$Arguments = @{}) {
  $body = @{ jsonrpc = "2.0"; id = 1; method = "tools/call";
             params = @{ name = $Name; arguments = $Arguments } } | ConvertTo-Json -Depth 10
  $r = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8765/mcp" `
         -ContentType "application/json" -Body $body `
         -Headers @{ Authorization = "Bearer $Token"; Accept = "application/json, text/event-stream" }
  if ($r.result.isError) { throw $r.result.content[0].text }
  $r.result.content[0].text | ConvertFrom-Json
}
```

Set the date of the check and the company name. Use the exact name that
TallyPrime shows.

```powershell
$AsOf    = "2026-11-30"
$Company = "<the exact company name>"
```

### 3.1 status

```powershell
Call-Bridge "status" | ConvertTo-Json -Depth 5
```

The answer must hold `"tally": "up"`, and your company with `"open": true`.
Write down `bridge_version`. If the call fails, stop and read section 5.

### 3.2 Number 1: the trial balance

```powershell
$tb = Call-Bridge "trial_balance" @{ as_of = $AsOf; company = $Company }
$tb.groups | Format-Table name, debit, credit
$dr = [decimal]0; $cr = [decimal]0
foreach ($g in $tb.groups) { $dr += [decimal]$g.debit; $cr += [decimal]$g.credit }
"Debit total:  $dr"
"Credit total: $cr"
"Truncated: $($tb.truncated)"
```

The tool reads the closing balance of each group, from 1 April of the
financial year to `$AsOf`. `truncated` must be `False`. If it is `True`, the
totals are not complete.

In TallyPrime:

1. Go to **Gateway of Tally › Display More Reports › Trial Balance**.
2. Press **Alt+F2** (Period). Set it from 1 April of the year to the date
   of `$AsOf`.
3. Compare each group row: the debit and the credit.
4. Compare the **Grand Total** row with the two totals of PowerShell.

### 3.3 Number 2: one bank ledger

Pick one bank ledger that has entries in the month. The range is 92 days
or less.

```powershell
$Bank = "<the exact bank ledger name>"
$ls = Call-Bridge "ledger_statement" @{ ledger = $Bank; from_date = "2026-11-01"; to_date = $AsOf; company = $Company }
"Opening: $($ls.opening.amount) $($ls.opening.side)"
"Closing: $($ls.closing.amount) $($ls.closing.side)"
"Rows:    $($ls.row_count)  Truncated: $($ls.truncated)"
$ls.rows | Format-Table date, voucher_type, number, ledger, amount, side
```

In TallyPrime:

1. Go to **Gateway of Tally › Display More Reports › Account Books ›
   Ledger**. Select the same bank ledger.
2. Press **Alt+F2**. Set the same period, 1 November to `$AsOf`.
3. Compare the **Opening Balance** and the **Closing Balance**, with the
   Dr or Cr side.
4. Compare the number of voucher rows with `row_count`.

### 3.4 Number 3: the receivables

```powershell
$os = Call-Bridge "outstanding" @{ side = "receivable"; as_of = $AsOf; company = $Company }
"Total: $($os.total.amount) $($os.total.side)"
"Bills: $($os.row_count)  Truncated: $($os.truncated)"
$os.bills | Format-Table date, ref, party, due, amount, side
```

In TallyPrime:

1. Go to **Gateway of Tally › Display More Reports › Statements of Accounts
   › Outstandings › Receivables**.
2. Press **F2** (Date). Set the date of `$AsOf`.
3. Compare the total of the **Pending Amount** column with `Total`.
4. Compare the number of bills with `Bills`.

## 4. Record the result

Write the result as a comment on task 5221. Use this table. Put no token
and no customer name in the comment.

| Number | Bridge | TallyPrime | Same? |
|---|---|---|---|
| Trial balance, debit total | | | |
| Trial balance, credit total | | | |
| Bank ledger, opening | | | |
| Bank ledger, closing | | | |
| Bank ledger, rows | | | |
| Receivables, total | | | |
| Receivables, bills | | | |

Also write the bridge version, the TallyPrime release and the date of the
check. For each row that is not the same, write both numbers and the screen
that you used.

## 5. When a call fails

| What you see | What to do |
|---|---|
| `TallyPrime is not running on the office machine.` | Open TallyPrime. Check step 2.2: Server or Both, port 9000 |
| `No company is allowed yet.` | Open the setup page again (step 2.4). Tick the company |
| 401 from `Invoke-RestMethod` | The token is wrong. Make a new token on the setup page (step 2.7) |
| A plain sentence about the date range | The bridge reads only the open financial year. Use a date in that year |
| The service does not answer on port 8765 | In an administrator PowerShell, run `Get-Service TallyBridge`, then `Start-Service TallyBridge` |

To remove the bridge, use **Settings › Apps › Tally Bridge › Uninstall**.
The uninstall removes the service, the firewall rule, the stored hashes and
the local copy.
