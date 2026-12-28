# SPDX-License-Identifier: Apache-2.0
"""Walkthroughs: a file with steps and what must be seen, played with no AI.

* `flows.model` -- what a file says, as plain values;
* `flows.schema` -- the words a file may use, and the JSON schema an editor checks it with (`protocol/flows/v1`);
* `flows.read` -- a file's text in, a `Walkthrough` out, or every fault with its line;
* `flows.expand` -- the parts that stand in files of their own, a play for each row of data, and choosing by tags;
* `flows.write` -- a `Walkthrough` in, its text out, with the comments, the order and the line ends of the file before.

Nothing here knows a device. These modules import neither `core` nor `connectors`, so a file can be read and checked on
Linux and on Windows, where no simulator runs.
"""
