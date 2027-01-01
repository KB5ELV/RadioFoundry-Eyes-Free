# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors

RadioFoundry Voice Pack Builder for macOS

Move RadioFoundry Voice Builder to your Applications folder. Download the ZIP
for your Mac: a Mac with Apple silicon lists a Chip in About This Mac, and an
Intel Mac lists a Processor. The Intel app also runs on Apple silicon, more
slowly. You can also open a saved .rfvp file with the app.

The app isn't signed yet, so macOS stops it the first time you open it. On
macOS 15 Sequoia and later, open the app and close the warning. Then open
System Settings, go to Privacy & Security, and select Open Anyway below the
message about RadioFoundry Voice Builder. Confirm with your password, then
select Open Anyway once more. On macOS 14 and earlier, Control-click the app,
choose Open, then select Open in the warning. After that, the app opens
normally.

Press F1 for help. On a laptop keyboard, hold fn with the function keys (F1,
F5, F6 and F8). Tab and Shift+Tab move between controls. Ctrl+Tab switches
between Build and Radio. F8 moves to the status report. Command+Q quits.

1. Leave the radio menus in English. Choose a spoken language and an installed
   voice in the same language. To add voices, open System Settings, go to
   Accessibility, then Spoken Content, open the System voice menu and choose
   Manage Voices. The Polish, Croatian, Slovenian and Russian translations need
   a native speaker to review them before use.
2. Press Command+F to find a prompt. Press Return to move to the list, use the
   arrow keys to choose a prompt, then Tab to edit the spoken text. F5 plays it
   through the radio codec. F6 plays it before encoding. Escape stops playback.
3. Command+S saves the text as a TSV file. Command+T opens a TSV file.
   Command+B builds the entire voice pack. Escape cancels the build. Check the
   voice's license before sharing a pack: many Mac voices are licensed for
   personal use only. The app includes no voices or recordings.
4. On the Radio page, Command+O opens an existing pack. To hear a recording,
   enter the English text shown on the screen and press F5. Choose your radio
   model and select Check file offline. This works with the radio disconnected.
5. To install the pack, connect only the selected radio. Start it normally with
   RadioFoundry and voice support. Leave the port blank for automatic detection
   or enter a port such as /dev/cu.usbmodem1101. Select Write to radio and
   confirm the file and model. Keep the cable connected until the operation
   finishes and the radio restarts. Compare with radio checks the installed
   pack and also restarts the radio. Both actions require confirmation.
6. If prompts are off, hold # while switching the radio on and release it when
   you hear the level you want.

If something goes wrong, the builder writes the details to
~/Library/Logs/RadioFoundry/voice-builder.log. Attach that file to a bug
report.
