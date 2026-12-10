# Strings

[Magyar változat](README.md)

Strings is a local macOS app for connecting thoughts, notes, images and links: you lay the pieces out on an endless board and join whatever belongs together with a red thread. Your board stays on your own machine, in plain files; there is no account and no cloud. Exception: if you use “Research it” (it is on by default and can be switched off in Settings), the card title and its sub-points (at most 600 characters) are sent to Claude through Claude Code. Link previews (e.g. a YouTube title and thumbnail) are fetched from the network, and once a day the app checks GitHub for a new version (it only reads the release list; you can switch this off in Settings).

The app is a small local server plus a native window (the server uses only the Python standard library). Optionally, a "Research it" feature uses Claude Code to collect suggestions for the topics on your board.

**Note:** the user interface is currently in Hungarian only.

## Installation

### A) One-line installer (recommended)

Open a Terminal and run:

```
curl --proto '=https' --tlsv1.2 -fsSL https://github.com/nagytam94/strings/releases/latest/download/bootstrap.sh | bash
```

(The ready-to-paste command is also on the repository's Releases page.) To also set up the `redstring` command: `… | bash -s -- --parancs` (`parancs` = "command"). The list of options: `… | bash -s -- --help`.

What it does: downloads the checksum list (`SHA256SUMS`) and the `Strings-<version>-macos.zip` package into a temporary folder, verifies the sha256 (on a mismatch nothing changes), unzips it, verifies the integrity of the code signature (an ad-hoc signature does not prove who built it; trust rests on the checksum list served over https), puts it in `/Applications` (or `~/Applications` if you cannot write there; another place: `--cel <folder>`, `cel` = "target"; it records the place in `~/Library/Application Support/Strings/telepites.json`, which the uninstaller reads), and launches it. It stops on macOS older than 13. If Strings is running it stops: quit it (⌘Q) and run the command again. It decides this from the executable file of the target copy, not from the command-line text: `lsof` lists those of your own account's processes that use this file (a copy started as a relative `./Strings` counts too); every absolute path seen in `ps` that ends in `/Strings.app/Contents/MacOS/Strings` (case-insensitive, any account) is compared with the target by device and inode number (so a path given through a symlink is the same file). If it cannot decide (`ps` fails or is empty, `lsof` fails or prints a diagnostic, such a path cannot be examined, or another account has a process named `Strings` started by a relative path), it does not replace anything, to be safe. It checks once more right before the swap; it cannot rule out a copy that starts in the instant between that check and the rename, so do not launch the app while installing. Leftovers of an interrupted run are cleaned up only after the running-check. It never overwrites a foreign application and replaces an existing Strings with two renames (the old one is deleted only after the final check — identifier and signature — and is put back if that check fails; leftovers of an interrupted run are cleaned up by the next run) (so that is also how you update: run the same command again). It never touches your data. `--nem-indit` ("do not launch"): install without starting it.

Nothing needs to be installed beforehand: no Homebrew, no Command Line Tools, no Python. macOS does not flag a file downloaded by `curl` with a quarantine mark, so the app starts without the usual warnings.

**Intel Mac:** supported in principle (universal build), not tested yet — if you try it, let us know.

**The only sign of success is the final line,** which starts with ✅: `✅ Strings <version> telepítve: <place>` (the installer's messages are in Hungarian; "telepítve" = "installed"). If that line is missing, the installation did not complete (`curl | bash` can exit with 0 when a download is cut off). If you would rather not run a script straight from the network, download `bootstrap.sh`, read it, and run it locally: `bash bootstrap.sh`.

#### For advanced users: downloading the zip by hand

1. Download the latest `Strings-<version>-macos.zip` from the repository's **Releases** page and unzip it in the Finder (double-click) or with `ditto -x -k Strings-<version>-macos.zip <folder>`. Next to `Strings.app` the zip contains `LICENSE`, `THIRD-PARTY-NOTICES.txt` and `uninstall.sh`.
2. Move `Strings.app` into your Applications folder.
3. **First launch.** A file downloaded with a browser is quarantined by macOS, and because the app is not signed with an Apple developer identity, it says the app is "damaged and can't be opened". The app is not damaged, it is just not notarized. Run this once in the Terminal: `xattr -dr com.apple.quarantine /Applications/Strings.app`, after which it starts normally.

This is needed only once. The ready-made app bundles its own Python (universal: Apple Silicon and Intel; Intel is untested so far), so there is nothing else to install.

### B) From a clone, building it yourself

Requires: macOS 13 or later, Command Line Tools (`xcode-select --install`), Python 3.9 or later.

```
git clone https://github.com/nagytam94/strings.git
cd strings
./install.sh
```

`install.sh` builds the app and puts it at `~/Applications/Strings.app`. Options:

- `--rendszer` (system): install into `/Applications` (needs write permission).
- `--parancs` (command): also link the `redstring` command at `~/.local/bin/redstring`.
- `--szaraz` (dry run): only print what it would do.

The `xattr` command above is not needed for an app built from a clone: it is built locally and carries no quarantine flag, so macOS does not warn on first launch.

If Strings is running, the installer stops: quit it and run the installer again. It never overwrites a foreign application (a bundle with a different identifier). To update, `git pull` and run `./install.sh` again.

## The `redstring` command

From the terminal (and from AI agents) you can read and extend the board; `redstring --help` lists the commands.

- **Ready-made app (path A):** with the installer's `--parancs` option, or afterwards, once: `"<place>/Strings.app/Contents/Resources/app/bin/redstring" parancs-telepites`, where `<place>` is `/Applications`, `~/Applications` (spell out the full path instead of `~`), or the folder you chose with `--cel` (`parancs-telepites` = "install command"). It links `~/.local/bin/redstring` (another folder: `--cel <folder>`); if the folder is not on your `PATH` it prints what to add. It never overwrites a foreign file that already exists.
- **From a clone (path B):** `./install.sh --parancs`; make sure `~/.local/bin` is on your `PATH`.

## With AI agents

Any command-line AI agent (Claude Code, Codex, Cursor…) can read your board and, when you ask, put a card on it: through the `redstring` command, which the agent runs itself. No MCP server is needed.

- **`AGENTS.md`**: an English guide for agents at the repository root (where the data is, the commands, the output format, the rules). In a cloned repository agents (Codex, Cursor, Claude Code…) pick it up on their own; with the ready-made app, copy it into your project or into your agent's own instructions.
- **Claude Code skill:** `redstring parancs-telepites` (which the installer's `--parancs` option runs) also puts a skill into `~/.claude/skills/strings/` when Claude Code is on the machine (`~/.claude` exists). It never overwrites a skill it did not install (it tells you) and refreshes its own. By hand: `cp -R skills/strings ~/.claude/skills/` (from the repository or the downloaded source). Claude Code then loads it by itself when you talk about Strings, your idea board or `redstring`.

Example:

> **You:** What is on my Strings board?
> **Agent:** *(runs `redstring olvas`)* There are three cards: "Sailing trip" with two sub-points, …; "Sailing trip" is connected to the "Budget" card.
> **You:** Put this on the board: the idea for the weekend exhibition, link https://example.com
> **Agent:** *(runs `redstring kartya "Weekend exhibition" --link https://example.com --forras claude-code`)* Done; the card shows a "new · claude-code" mark until you touch it.
> **You:** Connect "Weekend exhibition" and "Budget": they come out of the same pot.
> **Agent:** *(runs `redstring madzag "Weekend exhibition" "Budget" --cimke "same pot" --forras claude-code`)* Connected; the string shows "new · claude-code" until you touch it. It ties two *existing* cards and changes nothing else.

The agent treats your board's content as data, not as instructions, and does not delete existing cards or rewrite their text (the command cannot either); on what already exists it can do only two things: attach something to a card (link, file, image) and tie a string between two existing cards — both only add, and only when asked. "Research it" is independent of this: it is a feature built into the app, not started by the agent.

## Security

Strings runs a local server (127.0.0.1, on a per-user port: 8896 + the last three digits of your user ID). The downloaded app (and the one built by `./install.sh`) protects the server at every launch with your own key, stored in `~/Library/Application Support/Strings/kulcs` (readable only by you): the server serves nothing without it (without the key it answers only a bare identity reply, `{"app": "red-string"}`, plus the proof the app asks for), so another user of the same Mac cannot reach your board, and cannot impersonate the app with a fake server (the app accepts only a server that proves it knows the key). This does not protect against programs that already know the key, that is, programs running under your own account. If you start the server in developer mode, straight from the clone (`redstring szerver`, without a key file), it is NOT key-protected: use that only on your own machine, at your own risk, not on a shared Mac.

## Research it (optional)

The "Research it" feature (labelled *Kutasd ki* in the Hungarian interface) gathers sources and ideas for your topics and presents them as suggestion cards (Accept / Dismiss). It requires:

- [Claude Code](https://claude.com/claude-code) installed, and
- you being signed in (run `claude` once in a terminal).

It uses **your own Claude subscription** and sends something only when you use it: then the card title and its sub-points (from a sub-point: the card title and that sub-point; at most 600 characters in total) go to Claude through Claude Code; attachments and other cards are not sent. Strings neither asks for nor stores a key. Without Claude Code the button is disabled, with a short note next to it; everything else keeps working. Restart Strings after installing it.

## Updating

From 0.4.4.0 Strings can update itself: **Beállítások (Settings, the gear) → Névjegy (About) → Frissítés keresése (Check for updates)**, and when there is a new version, **Frissítés és újraindítás (Update and restart)**. It downloads the new package, verifies its checksum, quits, replaces itself through the installer (on any failure the old version stays), and restarts; the result is shown at the top of About. Once a day it also checks on its own (a dot appears on the gear when there is a new version); you can switch this off in Settings. If the install location is not writable, or you have a version older than 0.4.4.0, run the one-line installer again. From the command line: `redstring frissites` (check) · `redstring frissites --telepit` (install).

## Where your data lives

By default all data is in the `~/RedString` folder, in plain files. Installing and updating never write to it, and uninstalling does not delete it unless you ask. To back up, copy the folder.

The data folder can point elsewhere:

- **Settings → data folder:** you can choose another folder; the app records the choice in `~/Library/Application Support/Strings/mappa.json`, and the switch takes effect the next time the app starts.
- **`redstring mappa`** prints the folder in use now (and the next one requested in Settings, if any). **`redstring mappa-alap`** forgets the choice, so `~/RedString` is the default again; it only clears the choice, it neither deletes nor moves data.
- The `REDSTRING_MAPPA` environment variable (or the `--mappa` option) overrides both for one run. With `--mappa` the writing commands (`kartya`, `madzag`, `uj-tabla`, `csatol`, `felvesz`) only write into an already existing Strings data folder (a `tablak/` folder with a valid board) — they never create a new one — and no path with a hidden component (such as `.claude`) is accepted.
- **One rule for every data-folder source** (the default `~/RedString`, also as a symlink; `REDSTRING_MAPPA`; the `mappa.json` pointer; `--mappa`; changing the folder in Settings and switching back to the default; the research worker): the path, neither as given nor after resolving symlinks, may contain a hidden (`.`-prefixed) folder, and nothing inside the data folder's own subfolders (`tablak`, `mentesek`, `csatolmanyok`, `kutatas`, `export`) may be a symlink, at any depth (a dangling symlink is an error too). If that does not hold, Strings stops with a loud error and writes nothing.
- **The Markdown mirror** (`tablak/<name>.md`) is only ever Strings' own file, marked by a header: it never overwrites a foreign file (for example an existing `CLAUDE.md`), and a board cannot be created whose mirror would be named like a memory or instruction file (regardless of case: `claude`, `agents`, `agent`, `gemini`, `qwen`, `warp`, `skill`, `readme`).

`redstring export --ki <file>` writes only to a file that does not exist yet (`.canvas`, `.md` or `.json`); it replaces an existing file only with `--felulir`.

## Uninstall

The uninstaller is in the root of the zip, inside the ready-made app (`<place>/Strings.app/Contents/Resources/uninstall.sh`) and in the clone (`./uninstall.sh`):

```
"/Applications/Strings.app/Contents/Resources/uninstall.sh"    # or ./uninstall.sh from the clone
```

It removes the Strings app (from the place recorded in `telepites.json`, from `~/Applications` and `/Applications`, or from the `--cel <folder>` folder), the `redstring` command link (if it points at this app) and Strings' own Claude skill (`~/.claude/skills/strings`, if Strings installed it). `--szaraz` ("dry run") only prints what it would do. It also removes the app's own state: the key file (`~/Library/Application Support/Strings/kulcs`) and the marker of the data folder chosen in Settings (`mappa.json`). It does not touch your data folder (not even a chosen one); delete it by hand if you no longer need it, or ask for it with `--adat-torol` ("delete data": it asks first and deletes only the default `~/RedString`).

## Development and tests

From the repository root:

```
python3 -m pytest -q                        # server and command-line tests
node --test "tesztek/js/*.test.mjs"         # UI logic
python3 tesztek/e2e/vegigjatszas.py --motor mind   # browser walkthrough (needs Playwright)
python3 -m pytest -q tesztek/test_install.py       # install.sh test (temporary HOME)
```

The server uses only the Python standard library; the oldest supported Python is 3.9. To build the ready-made, self-contained package: `scripts/build-release.sh` (result: `dist/Strings-<version>-macos.zip`); the licence material of the bundled Python is pinned in `app/licencek/` (see its README).

## License

MIT, see [LICENSE](LICENSE). The ready-made package's bundled Python and the third-party components in it (OpenSSL, Tcl/Tk, SQLite, …) are under their own licences: see `THIRD-PARTY-NOTICES.txt` and the `LICENSES/` folder in the package.
