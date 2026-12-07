#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The RadioFoundry Authors
"""`rfoundry log` asks the radio for its view's crash section, by number (docs/spec/debuglink.md: section 21), and
prints the record. It used to pass a list and stop with "'list' object cannot be interpreted as an integer"."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from rfoundry import cli, debuglink


class Args:
    port = None
    raw = False
    save = False


class LogTest(unittest.TestCase):
    def run_log(self, record):
        asked = []

        class Link:
            def __init__(self, port):
                pass

            def view(self, section):
                asked.append(section)
                return record

            def close(self):
                pass

        found = {"port": "/dev/x", "board": "MD-UV380", "git": "03b24515"}
        with mock.patch.object(debuglink, "probe", lambda *a, **k: found), mock.patch.object(debuglink, "Link", Link), \
                mock.patch.object(cli, "say") as said:
            self.assertEqual(cli.cmd_log(Args()), 0)
        return asked, [c.args[0] for c in said.call_args_list]

    def test_asks_for_the_crash_section(self):
        asked, out = self.run_log({"crash.built": "1", "crash.valid": "1", "crash.kind": "1"})
        self.assertEqual(asked, [21])
        self.assertIn("crash.kind=1", out)

    def test_no_record(self):
        asked, out = self.run_log({})
        self.assertIn("no crash record", out[-1])


if __name__ == "__main__":
    unittest.main()
