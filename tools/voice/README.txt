# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors

RadioFoundry Voice Pack Builder for Windows

Run the standalone RadioFoundryVoiceBuilder.exe directly. If you use the ZIP,
extract the entire archive and keep the _internal folder beside the program.
You can also open a saved .rfvp file with the program.

Press F1 for help. Tab and Shift+Tab move between controls. Ctrl+Tab switches
between Build and Radio. F8 moves to the status report.

1. Leave the radio menus in English. Choose a spoken language and an installed
   SAPI 5 voice in the same language. Windows installations of RHVoice work here.
   A voice installed only as a screen reader add-on may be missing. The Polish,
   Croatian, Slovenian and Russian translations need a native speaker to review
   them before use.
2. Press Ctrl+F to find a prompt. Press Enter to move to the list, use the arrow
   keys to choose a prompt, then Tab to edit the spoken text. F5 plays it through
   the radio codec. F6 plays it before encoding. Escape stops playback.
3. Ctrl+S saves the text as a TSV file. Ctrl+T opens a TSV file. Ctrl+B builds
   the entire voice pack. Escape cancels the build. Check the voice's license
   before sharing a pack. The program includes no voices or recordings.
4. On the Radio page, Ctrl+O opens an existing pack. To hear a recording, enter
   the English text shown on the screen and press F5. Choose your radio model
   and select Check file offline. This works with the radio disconnected.
5. To install the pack, connect only the selected radio. Start it normally with
   RadioFoundry and voice support. Leave the port blank for automatic detection
   or enter a port such as COM3. Select Write to radio and confirm the file and
   model. Keep the cable connected until the operation finishes and the radio
   restarts. Compare with radio checks the installed pack and also restarts the
   radio. Both actions require confirmation.
6. If prompts are off, hold # while switching the radio on and release it when
   you hear the level you want.

If something goes wrong, the builder writes the details to
%LOCALAPPDATA%\RadioFoundry\voice-builder.log. Attach that file to a bug report.
