# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-11-22

### Added

- First release: a fast, low-memory file crawler with a library API and the `crawler`
  command.
- Commands `tree`, `find`, `stats`, `clean-cache`, `dedupe`, `remove-empty-dirs`,
  `move`, `remove`, `rename`, `rename-case`, `strip`, `join`, `split`, `compress` and
  `extract`, each changing command with `--dry-run`.
- Command options can go anywhere on the line, and commands can be chained with shell
  pipes or in a single call.

