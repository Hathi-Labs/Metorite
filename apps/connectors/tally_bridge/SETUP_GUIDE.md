# Set up the Tally connector

> Each `[CAPTURE n]` marks a screenshot. A Windows computer with TallyPrime
> must take each one. Every capture is "Not taken" today.

This page shows how to connect the books in TallyPrime to Metorite. It takes
about 15 minutes. You need a person who can sign in to Windows as an
administrator, and an admin of your company in Metorite.

The connector only reads, and it cannot change your books. The connector calls out
to Metorite over HTTPS. You open no port, you change no router, and you send no
password to anyone.

## Before you start

**Pick the machine.** Use the computer that runs TallyPrime with your company
data. Install the connector on that computer, and on no other one. Keep it on
during office hours. Metorite can read the books only while it is on.

**Get the installer.** Your Metorite admin gives you a file such as
`MetoriteConnectorSetup-<version>.exe`.
If your admin has the download on, the pairing screen in Metorite has a
**Download the program** button. Otherwise the admin gives you the file by a
private path, such as a USB drive. This build has no signature yet.

**Install.** Run that file as an administrator. Windows
SmartScreen warns about an unsigned program. Click **More info**, then **Run
anyway**. When the install ends, keep **Show the Tally Bridge icon** and **Open
the setup page** ticked, and click **Finish**. The setup page opens in your
browser and shows the wizard.

**Turn on the Tally connection.** TallyPrime must answer on port 9000 of this
computer.

1. Open TallyPrime.
2. Press **F1 (Help)**, then open **Settings**, then **Connectivity**, then
   **Client/Server Configuration**.
3. Set **TallyPrime acts as** to **Server** or **Both**.
4. Set the **Port** to **9000**.
5. Save, then restart TallyPrime.

`[CAPTURE 1: the Client/Server Configuration screen, with Server and port 9000. Not taken: needs Windows with TallyPrime.]`

The connector blocks port 9000 from the network, so only this computer reaches
it.

## The wizard

The wizard shows one card for each step. Click **Back** to go to the step
before.

### 1. Welcome

The card says "Connect TallyPrime to Metorite in a few minutes." Read the line
"Read only. Your books cannot be changed." Click **Get started**.
If your admin disconnected this computer, the card says so. Click **Connect again** in place of **Get started**.

`[CAPTURE 2: the welcome card. Not taken: needs Windows.]`

### 2. Your company domain

1. Type your company domain, such as `example.com`. It is the domain of your
   work email.
2. Wait for the line "TallyPrime found on this computer".
3. The line may say "TallyPrime is not running, or its server is off". Then
   open TallyPrime and do the section "Turn on the Tally connection". Click
   **Look again**.
4. If the line adds "but no company is open", open a company in TallyPrime.
5. Click **Continue**.

`[CAPTURE 3: the domain card, with TallyPrime found. Not taken: needs Windows with TallyPrime.]`

### 3. What may Metorite read?

Tick the companies that Metorite may read. Click **Continue**.

Metorite reads only the companies that you tick. Each financial year is its own
company in TallyPrime. Tick the years that you want.

`[CAPTURE 4: the companies card. Not taken: needs Windows with TallyPrime.]`

### 4. Give this code to your administrator

1. The card says "Give this code to your administrator". It names the server
   that the code is for. If it shows a warning, ask your admin before you give
   the code. It shows a large
   code, such as `WDJB-MJHT`. The pairing starts only when this card opens.
2. Give this code to an admin of your company in Metorite. The code works once.
3. The line "Works once. Ends in 10 minutes." counts down. The page says
   **Waiting for approval…**.
4. If the code ends, or you made a mistake, click **Cancel**. The wizard goes
   back to the companies card. Click **Continue** there for a new code.

`[CAPTURE 5: the code card, with the countdown. Not taken: needs Windows.]`

### 5. The admin approves (in Metorite)

The admin of your company does these steps in Metorite:

1. Open **Admin**, then **Integrations**. Click **Add**, then **Pair a local
   connector**. The entry shows only when your organization has the connector
   feature on.
2. Type the code in **Code from the program**. Click **Look up**.
3. Check **Machine**, **Companies** and **Company domain** on the screen. If the
   domain is not your organization, the screen warns you. Tick **I know this
   company** only if you know it.
4. Give the connector a **Name**. Pick who can use it.
5. Read the **Data notice**. Tick **I have read this notice and I accept it**.
6. Click **Approve**. The screen says "Waiting for" and the computer name.
   Click **Done**.

You do nothing on this computer. The wizard moves to step 6 when the admin
approves.

`[CAPTURE 6: the Pair a local connector screen in Metorite. Not taken: needs a Windows setup page to give the code.]`

### 6. Connected

The card shows the heading **Connected**, then "to" and the name of the company that approved.

1. Make sure that this is your company.
2. Under "Is this your company? Type its name to confirm.", type the name
   exactly as the card shows it. The button stays off until the name is right.
3. Click **Yes, that is us**.
4. If you do not know the company, click **Not us**. The connector then deletes
   the pairing.

The connector sends no data before you confirm.

`[CAPTURE 7: the confirm card, with the typed name. Not taken: needs Windows.]`

The card then shows **Connected** and the facts **TallyPrime**
(**Running** or **Closed**), **Companies** and **Last question**.

## Keep it running

The connector starts with Windows, before anyone signs in. TallyPrime does not.
Metorite can read the books only while TallyPrime is open. The card **Keep it
running** has two switches:

- **Start TallyPrime when a person signs in.** TallyPrime then opens at each
  sign-in.
- **Keep this computer awake.** Windows then does not sleep while the
  connector runs.

Click **Save** after you change a switch.

### The tray icon

The installer puts an icon in the Windows tray. It starts at each sign-in. The
icon has three states, and its tooltip names the state:

- **Connected** (green). The connector works and TallyPrime is open.
- **TallyPrime is closed** (amber). Open TallyPrime.
- **Not connected** (grey). The connector is not linked, or it is not running.
  It also shows when the status file is more than 9 seconds old.

A click on the icon opens the setup page. Windows asks you to allow it, so an
administrator must agree. The menu of the icon has **Open setup** and **Quit**.
**Quit** closes the icon only, and the connector goes on.

An administrator sets the path of TallyPrime once, in the settings file:
`TALLY_EXE`, such as `C:\Program Files\TallyPrime\tally.exe`. The page shows
this path. It cannot change it, because the sign-in task runs that program for
each person who signs in.

**If the page says that the sign-in task is off.** The connector makes the task
only when users cannot change TallyPrime, its folder or the files in it. A
link (a junction) in the path of TallyPrime also stops it. Otherwise the task
would run a changed program for each person who signs in. TallyPrime at
`C:\TallyPrime` often fails this check. An administrator does one of these:

- Lock the folder. Open a command prompt as an administrator, and run the three
  `icacls` commands that the message shows, in their order. They give full
  control to SYSTEM and the administrators, and only read to users. Move the
  company data out of that folder first, or users cannot save it.
- Or install TallyPrime under `C:\Program Files`.

Then click **Save** again.

`[CAPTURE 8: the Keep it running card, with the path and the two switches. Not taken: needs Windows.]`

## Check

1. In Metorite, open **Admin**, then **Integrations**. The connector row shows
   "Connected. Last call" and the time.
2. In the chat, ask one question for a test, such as the balance of one ledger.
3. Compare the answer with TallyPrime.

`[CAPTURE 9: Integrations, with the connector row Connected. Not taken: needs a paired Windows computer.]`

## Fix a problem

| What Metorite shows | What it means | What to do |
|---|---|---|
| "TallyPrime is closed on OFFICE-PC." | The connector runs, but nobody has TallyPrime open | Open TallyPrime with your companies. Turn on **Start TallyPrime when a person signs in** |
| "The program on OFFICE-PC has not called for 12 minutes." | The computer is off or asleep, or it has no internet | Turn the computer on and wake it. Turn on **Keep this computer awake** |
| "Waiting for OFFICE-PC. The customer confirms there." | The admin approved, and nobody confirmed the company name | Open the setup page on that computer, then do step 6 |
| The setup page: "The sign-in task is off" | Users can change the TallyPrime program or its folder | Lock the folder, or install TallyPrime under `C:\Program Files` |
| "Pair this machine again." | The pairing ended, or an admin disconnected it | Do the wizard again from step 1. The code shows after step 3 |
| The answer is about the wrong company | Somebody ticked the wrong company | Open the setup page, click **Change the companies**, tick the right ones, then click **Continue** |

## Disconnect

You can disconnect in two places. Each one stops the chat tools at once.

- **In Metorite:** an admin opens **Admin**, then **Integrations**, opens the
  connector row, and clicks **Disconnect**.
- **On this computer:** open the setup page and click **Disconnect**.

To remove the connector, uninstall **Tally Bridge** in **Settings**, then
**Apps**. The uninstall also deletes the link and the local copy of the books.
