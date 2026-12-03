# SPDX-License-Identifier: Apache-2.0
"""Motion on a device's screen, measured from a run of its pictures, so an agent can check an animation without a
person watching it.

* `frames` -- the pictures decoded grey and small, the parts of them to leave out, and how much changed between two;
* `tracking` -- following a region's content from picture to picture, as its position in points;
* `analysis` -- the run as a report: when the screen moved, where it held still mid-motion (a hitch), where it changed
  all at once (a jump), when it settled, and each tracked region's path;
* `checks` -- what an agent expects of the run, each judged passed, failed or not judgeable, with where;
* `sheet` -- a contact sheet of the pictures that matter, kept as evidence.

All of it is pure: it takes pictures and times, never a device, so every rule is tested on made-up pictures. The
capture that feeds it is `core.motion`; the tool is `sim_motion`.
"""
