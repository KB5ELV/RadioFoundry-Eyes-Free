<!-- SPDX-License-Identifier: MIT -->

# Fusion (C4FM) and Wires-X rooms

Yaesu System Fusion, called C4FM on the radio. A Fusion channel carries voice and callsigns, and a node on the air —
a repeater, or a gateway linked to the Wires-X network — can be asked which room it is in and told to change rooms.

> **Not every radio has this.** The radio reference says which of your radios does
> ([Radio reference](23-radios.md)). A radio whose build leaves the rooms out has no **YSF Rooms** row in Tools.

## What a Fusion channel is

A channel whose mode is C4FM. The codeplug record carries the callsign it sends and the destination it calls, and the
radio shows DN (digital narrow) or VW (voice wide) while a call plays.

| On the channel | What it means |
|---|---|
| `DN` | Digital narrow: the normal Fusion voice mode, 12.5 kHz |
| `VW` | Voice FR: the wide mode, on a radio whose build has it ([Radio reference](23-radios.md)) |
| A callsign where the talk target is | The Fusion destination in the channel record, or the one you picked |
| `ALL` | The channel calls everyone (a radio ID mode destination) |

There is no talkgroup and no timeslot: Fusion has a destination callsign (a node, a room, or `ALL`), and a DG-ID that
works like a sub-audible group inside it.

## YSF Rooms (Wires-X node commands)

The node you hear can be asked about itself, joined to a room and taken out again. This is the Wires-X "X" button's
job, done from the radio's menu: **Tools > YSF Rooms**, or the **Room** tile (key 6) in the quick settings on a
Fusion channel.

The page talks to the node over the air, so it works only while the channel is on a Fusion frequency a node answers
on — a local repeater, or a hotspot gateway linked to Wires-X. It does not need the internet on the radio: the node
does the linking.

### The page

| Row | What it does |
|---|---|
| Talk to | The destination this radio calls (what the Room tile shows). OK types it: `ALL`, a room, or a node |
| Refresh | Asks the node for its status. This is also how the page fills in after you open it |
| Node ID | The node's number, read-only |
| Node | The node's callsign, read-only |
| Node name | The node's name, read-only |
| Room ID | The room the node is in, read-only |
| Room | The room's name, read-only. "No room" when the node is not in one |
| Saved room | The room this radio keeps, read-only. OK joins it again, without typing the number |
| Save room | OK keeps the room the node is in as Saved room, for the next time |
| Connect | Type the room's ID with the digits while this row is focused, then press OK. It joins that room |
| Disconnect | Leaves the room the node is in |
| Room list | The node's rooms, a page at a time |
| Search | Types text and asks the node for the rooms whose names match |

Every command is a short data transmission the radio keys by itself: nothing is held, and it takes about half a
second. "Waiting..." shows until the node answers; a command the node does not answer within 8 seconds is given up and
the rows keep the last reply.

### The keys, from Home

The page keeps every tool's number, so the same key path works on every radio
([Tools](05-keys-and-navigation.md)). On a Fusion channel:

| Step | Keys | What you see |
|---|---|---|
| Open Tools | **OK** then **6** | the Tools list |
| Go to YSF Rooms | **Down** to the bottom of the list | YSF Rooms is the last row; the digits only reach 1-9, so the last two tools are reached with **Down** |
| Open YSF Rooms | **OK** on YSF Rooms | Talk to, Refresh, the node's fields, Saved room, Save room, Connect, Disconnect, Room list, Search |
| Ask the node | **OK** on **Refresh** | "Waiting..." for up to 8 seconds, then the fields fill in |
| Move down | **Down** / **Up** | the highlighted row |
| Keep the room the node is in | **OK** on **Save room** | "Room saved"; Saved room shows the number |
| Join the saved room | **OK** on **Saved room** | the command goes out, as typing its number and pressing OK would |
| Type a room's number | digits while **Connect** is highlighted | the number and a caret in the row |
| Delete a digit | **Back** | one digit less; on an empty row **Back** leaves the page |
| Join | **OK** on **Connect** | the command goes out; the page returns to the node's fields |
| Leave the room | **OK** on **Disconnect** | Room goes back to "No room" |
| Browse the rooms | **OK** on **Room list** | the node's first page: ID, name and user count per row |
| Join from the list | **OK** on a room | it joins and the page returns |
| Search | **OK** on **Search**, then type, then **OK** | the matching rooms, picked like the list |
| Back out | **Back** on a room row, or **Back** again on the page | the list, then Home |

A row that is dimmed cannot be used: **Disconnect** while the node is in no room, for instance. A page with nothing in
it says "No rooms: ask the node for its list": press **Refresh** first.

While a command is out, another one is refused with "Rooms: waiting for the node". Off a Fusion channel the tool is
dimmed: it refuses itself with "YSF Rooms: on a Fusion channel", and so does every command on the page.

### Joining a room by number

1. **Tools > YSF Rooms** (or the Room tile), then Refresh once so the page knows the node.
2. Move to **Connect** and type the room's number with the number keys (BACK deletes a digit).
3. Press OK. The radio sends the connect command and the node joins the room.
4. Refresh, or wait for the next status: Room ID and Room show the room it joined. On a node linked to Wires-X the
   link state reads as in a room.

### Joining a room from the list

1. **Tools > YSF Rooms**, Refresh.
2. **Room list**: the node's first page, 8 rooms a page with their name, ID and number of users.
3. OK on a room joins it and returns to the page, where the room shows.

**Search** asks the node for rooms whose name contains what you type: OK on the text page sends the search, and the
result is a list you pick from the same way.

### Keeping a room

**Save room** keeps the room the node is in, so the next visit does not need the number. The radio writes it into its
codeplug, and **Saved room** joins it again with one OK. The Codeplug Editor shows the same number as the Fusion
setting **Saved room**; a CPS can write it there. The saved room belongs to the radio, not to the channel: it is
offered on every Fusion channel. It is only a number: whether it exists is up to the node being heard.

### Leaving a room

**Disconnect** on the page. The node leaves the room and the Room row goes back to "No room".

## The DG-ID

A DG-ID is Fusion's group number. A call is played when its DG-ID is the same as the channel's, or 00, which is
everyone. The radio sets its transmit DG-ID from the channel record; the quick settings have a **DG-ID** tile on a
Fusion channel to change it.

## Checking it works

There is no off-air test for this in the repository: the commands are built from the byte layout in
[docs/spec/ysf-modem.md](../spec/ysf-modem.md) 6 and the parser is tested against made-up replies, but a real node's
answers have not been recorded. If the page stays at "Waiting..." or the fields stay empty on a node you know is
there, note what the screen showed and open an issue.
