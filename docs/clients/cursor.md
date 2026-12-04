# Cursor

Add SimMirror to your project's `.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "sim-mirror": {
      "command": "uvx",
      "args": ["--from", "sim-mirror==3.12.0", "sim-mirror", "mcp"]
    }
  }
}
```

and enable the server in Cursor's MCP settings.

- **Which project**: `sim-mirror mcp` uses the folder it starts in. If the tools act on the wrong project, append
  `"--scope", "my-app", "--root", "/absolute/path/to/my-app"` to `args`.
- **Watch**: `sim-mirror open` in the same folder.

A copy of this configuration is in [examples/cursor](../../examples/cursor/).

Install the matching [four workflow skills](skills.md) into your app project's `.agents/skills` for interaction,
setup/recovery, builds/tests and evidence capture. MCP configuration alone does not install them.
