// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// The menu readout (core/ui/ui_voice.c, docs/spec/voice-prompts.md 5.1) on the simulated UI: after each key, what the
// player was asked to say. The player is a fake that keeps the texts; radio/voice.c has its own test
#include <stdio.h>
#include <string.h>
#include "sim/ui_sim.h"
#include "ui/ui_app.h"
#include "ui/ui_voice.h"
#include "radio/voice.h"
#include "config.h"

static int checks, failures;
#define CHECK(cond)                                                                                                \
	do {                                                                                                       \
		checks++;                                                                                          \
		if (!(cond)) {                                                                                     \
			failures++;                                                                                \
			printf("FAIL %s:%d: %s (said: \"%s\")\n", __FILE__, __LINE__, #cond, said);                \
		}                                                                                                  \
	} while (0)

// --- the fake player: what was queued since the last key, "|" between texts ---
static char said[1024];
static bool ready = true, busy;

bool voice_ready(void) { return ready; }
bool voice_busy(void) { return busy; }
void voice_stop(void) { busy = false; }
bool voice_say(const char *text)
{
	if (!ready)
		return false;
	size_t n = strlen(said);
	snprintf(said + n, sizeof said - n, "%s%s", n != 0 ? "|" : "", text);
	return true;
}

// As ui.c: a key stops the speech, the UI handles it, then the readout says what changed
static void after_key(void)
{
	said[0] = 0;
	ui_voice_key_done();
}

static void run(const char *script)
{
	char err[160];
	said[0] = 0;
	if (!sim_run(script, err, sizeof err)) {
		failures++;
		printf("FAIL script \"%s\": %s\n", script, err);
	}
}

static const char *screen(void)
{
	ui_app_status_t s;
	ui_app_status(&s);
	return s.screen;
}

int main(void)
{
	sim_set_key_hook(after_key);
	sim_reset(sim_geom_find("160x128"), SIM_MAP_K);
	run("wait:100");
	ui_voice_key_done();	// the first look: Home
	said[0] = 0;

	// Into a list: the title, then the focused row
	run("ok");
	CHECK(strcmp(screen(), "home") != 0);
	CHECK(said[0] != 0);
	char opened[sizeof said];
	strcpy(opened, said);

	// The focus moves: the row only, no title
	run("down");
	CHECK(said[0] != 0);
	CHECK(strncmp(said, opened, strlen(said)) != 0 || strlen(said) < strlen(opened));
	char row[sizeof said];
	strcpy(row, said);

	// Back up and down again: the same row says the same
	run("up down");
	CHECK(strcmp(said, row) == 0);

	// Back to Home: "home" and the channel
	run("back");
	CHECK(strncmp(said, "home|", 5) == 0);

	// On Home a new channel is said; the same channel again is not
	run("down");
	CHECK(said[0] != 0 && strncmp(said, "home", 4) != 0);
	run("long:mon");	// a key that changes nothing on screen
	CHECK(said[0] == 0);

	// A key that queued speech of its own (the status readout) isn't talked over
	busy = true;
	run("ok");
	CHECK(said[0] == 0);
	busy = false;
	run("back");

	// Settings: every row of the first group is said when focused
	run("ok");
	for (int i = 0; i < 6; i++) {
		run("down");
		CHECK(said[0] != 0);
	}
	run("back");

	// No pack: nothing is said, and the next key with one says the screen it is on
	ready = false;
	run("ok");
	CHECK(said[0] == 0);
	ready = true;
	run("down");
	CHECK(said[0] != 0);

	printf("# uiVoiceTest %s (%d checks, %d failures)\n", failures ? "FAILED" : "PASSED", checks, failures);
	return failures != 0;
}
