# Setup demos

The animated walkthroughs in the main README are generated, not recorded:

| File | Shows |
|------|-------|
| `setup-cloud.svg` | Clone, install, create an Atlassian API token, `claude mcp add`, ask a question |
| `setup-json-config.svg` | No clone: install uv, create a token, paste the JSON config (`uvx`), restart and check |
| `setup-any-site.svg` | Using it with any Atlassian site: which values change for Cloud, Data Center and company sites |
| `setup-write-access.svg` | Turning on writes: precautions, allow-lists, approval prompt, audit log, refused writes |
| `setup-linux.svg` | Linux: apt/dnf + uv, clone + `claude mcp add` or JSON config, company CA, check |
| `setup-windows.svg` | Windows PowerShell: winget installs, `.venv\Scripts`, Claude Desktop config, `where.exe uvx` |

```bash
python docs/demo/make_setup_demo.py     # regenerate all demos after editing the scenes
python docs/demo/make_setup_demo.py --demo setup-cloud --at 20 -o /tmp/frame.svg  # static frame
```

`tests/test_demo.py` fails if an SVG is out of date with the script, if a line is too wide for the
window, or if `VERSION` in the script doesn't match the package version (update it when
releasing). Commit the script and the SVGs together.

Placeholders only (`your-site.atlassian.net`, `you@example.com`, `your-api-token`): never put
real site names, emails, account ids / personal space keys or tokens in it; the test checks.

Want a real screen recording too? Record with QuickTime (File → New Screen Recording), then open
`README.md` on github.com → edit → drag the `.mp4` into the editor. GitHub uploads it and inserts a
link that plays inline. Don't commit video files to the repo.
