// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The RadioFoundry Authors
// A build too big for the radio (flasher/buildfit.js): the build service's error read as the memory and how far over.
// The parser stays for the tools that read such an error; the flasher itself builds nothing, so its build step no longer
// turns one into advice.

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { tooBig } from "../static/js/flasher/buildfit.js";

test("the service's too-big error gives the memory and the kilobytes over, rounded up", () => {
	assert.deepEqual(tooBig("too big: FLASH overflowed by 11208 bytes"), { region: "FLASH", bytes: 11208, kb: 11, memory: "flash" });
	assert.deepEqual(tooBig("too big: SRAM_L overflowed by 4100 bytes"), { region: "SRAM_L", bytes: 4100, kb: 5, memory: "ram" });
	assert.equal(tooBig("too big: CCM overflowed by 1 bytes").kb, 1);
	assert.equal(tooBig("too big: ROM overflowed by 2048 bytes").memory, "flash");
	// any other failure is not a fit problem
	for (const e of ["[build/custom/rfoundry_gd77.elf] Error 1", "unknown feature X", "", null, undefined])
		assert.equal(tooBig(e), null);
});

test("the build step has no service fit path: one error notice, with the report", () => {
	const src = readFileSync(new URL("../static/js/flasher/app.js", import.meta.url), "utf8");
	assert.doesNotMatch(src, /new FitError\(/);
	assert.doesNotMatch(src, /err\.fit \? notice/);
	assert.doesNotMatch(src, /import \{ tooBig \}/);
	assert.match(src, /const buildErrorNotice = \(err\) => \(err\.el \|\|= errorNotice\(err\.text, \{ rec: err\.rec \}\)\);/);
	assert.equal((src.match(/buildErrorNotice\(S\.build\.error\)/g) || []).length, 2);	// the build step and the update's
});

