# SimMirror documentation

## Start

- [Getting started](getting-started.md) -- from nothing to an agent tapping through an app, in a few minutes
- [Installation](installation.md) -- requirements, installing and updating, where files live
- [Troubleshooting](troubleshooting.md) and [the doctor](doctor.md)

## Use it from a client

- [Claude Code in a terminal](clients/claude-code-cli.md)
- [OpenAI Codex](clients/codex.md)
- [Cursor](clients/cursor.md)
- [Any other MCP client](clients/other-mcp.md)
- [Agent skills](clients/skills.md) -- workflows, portable installation and updates
- [Answers in fields](answers-in-fields.md) -- every tool's answer for a script to read, and the code of a refusal

## Use it with a real device or Android, and record

- [Real devices](real-devices.md) -- a cabled iPhone or iPad: its live screen, apps and logs, and WebDriverAgent for
  touch, typing and the element tree
- [Android](android.md) -- Android emulators and phones: adb, scrcpy's live screen, and Gradle builds and tests
- [Recording](recording.md) -- a screen as an MP4 or a GIF, with each touch drawn, and a demo in a pull request
- [Web content and layout audits](web-content.md) -- `sim_web` reads a web view's page through its inspector, and
  `sim_audit` measures a screen for small, overlapping, covered and unlabeled controls and cut or clamped text
- [Motion checks](motion-checks.md) -- `sim_motion`: play steps while taking pictures many times a second, and check
  hitches, jumps, settling and how regions moved, without a person watching
- [Visual checks](visual-checks.md) -- `sim_matrix`: one screen across orientations, text sizes, appearances and
  devices; `sim_compare` and `sim-mirror compare`: a screen against its baseline or a design, in a session or in CI
- [Test runs](test-runs.md) -- what `sim_test` can be asked for beside its tests: coverage and its change, the memory and
  thread checkers, repeats until a test fails, and a language
- [Walkthroughs](walkthroughs.md) -- a file with steps and what must be seen, played with no AI: `sim-mirror run` in a
  terminal or on a build server, `sim_flow` for an agent, and a player for a program that brings its own driver

## Change its settings

- [Step timeline](step-timeline.md) -- `timeline: true` on `sim_act` and `sim_motion`: the log lines, crashes and
  web console lines that came while each step played
- [What the viewer says](what-the-viewer-says.md) -- each reason a device cannot be seen or touched, and what helps
- [The settings panel](settings.md) -- every setting from the viewer, and a code at the terminal for the ones a page
  cannot change alone

## Put the viewer in your own app

- [An iframe](embedding/iframe.md)
- [The `<sim-mirror>` web component and the viewer library](embedding/web-component.md)
- [A Python host application](embedding/python-fastapi.md)
- [Several applications sharing the daemon](embedding/shared-daemon.md) -- a host token per application, each
  reaching only its own scopes and devices

## How it works

- [Screen understanding](screen-understanding.md) -- snapshots, refs, diffs, waits, and what each costs
- [Device state](device-state.md) -- `sim_device state`: how the device was left, a saved baseline, and reset to it
- [Performance measurements](performance.md) -- dated tool latency and response-cost results, raw samples and limits
- [Connectors](connectors.md) -- how SimMirror reaches a device, and what each can do
- [The app SDK](app-sdk.md) -- an app under development shares its own UIKit and SwiftUI views, so screens
  without accessibility labels read well
- [Security](security.md) -- the threat model and what keeps the daemon to itself
- [Architecture](architecture.md) -- the parts, the seams and the rules between them
- [Compatibility](compatibility.md) -- where SimMirror is expected to work, and where it was checked
- [Stability](stability.md) -- what the tools, the protocol and the embedding API promise not to break
- [Comparison](comparison.md) -- other tools in this space, factually

## Reference

- [Agent tools](reference/tools.md)
- [Configuration](reference/configuration.md)
- [Command line](reference/cli.md)
- [Screen protocol](reference/protocol.md)

## Contribute

- [Contributing](../CONTRIBUTING.md) and [the guide for AI coding agents](../AGENTS.md)
- [Writing a connector](contributing/connector-guide.md)
- [Validating agent skills](contributing/skill-validation.md)
- [Roadmap](roadmap.md)

The reference pages and the compatibility table are generated from the code (`make generate`); edit their sources, not
the pages.
