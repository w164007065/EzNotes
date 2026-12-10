# Contributing

[简体中文](CONTRIBUTING.md) · **English**

Thanks for taking the time to improve PeekRead. This project is small, and so are the rules.

## Filing an issue

- Search [existing issues](../../issues) first, to avoid duplicates.
- For bug reports, please include: your Windows version, the PeekRead version (it is at the top of `peekread.log`), reproduction steps, and the expected vs. actual result. If the problem is about layout, attaching a screenshot makes it much faster.
- `peekread.log` may contain paths to your books — strip them out before pasting.

## Sending a pull request

1. Open an issue first to describe what you want to change, so no effort is wasted (small changes such as typos or documentation fixes can go straight to a PR).
2. Fork → create a branch (`fix/xxx`, `feat/xxx`) → commit → open a PR.
3. In the PR description, state clearly: what changed, why, and how you verified it (screenshots / steps).

## Code conventions

- Single file `peekread.py`; there are currently no plans to split it into a package. Please reuse the existing structure where possible.
- Standard library + Pillow only. **Do not add new third-party dependencies** (especially no GUI framework).
- **No networking of any kind**: no telemetry, no update checks, no requests to any server. This is a hard line for the project.
- All Win32 calls go through `ctypes` with explicitly declared `argtypes`, so handles are not truncated on 64-bit.
- Use `os.path` for path handling; never hard-code drive letters or user names.
- If your change touches layout, please also verify that the reading position does not jump after changing font size / width / row count — this is the easiest thing to break.
- Commit messages should state what was done in one line, e.g. `fix: reading position shifts after narrowing the window`.

## About content

This project only *reads*. It will not gain any feature that downloads, scrapes or parses content from a website. PRs containing such code will be rejected.

## License

By submitting a PR you agree that your contribution is released under this project's [LICENSE](LICENSE) (free, non-commercial).
