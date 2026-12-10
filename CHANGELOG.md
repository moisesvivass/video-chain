# Changelog

What changed in each version, for the people who use video-chain. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- A Claude Desktop extension (`video-chain.mcpb`). Install it with a double click, enter your apps' keys in
  its settings form, and use video-chain from the chat with no terminal.
- Three MCP tools: `setup` says what is set up and what is missing, `connect` signs in to a network in your
  browser, and `approve` shows you the exact post in an approval card that only you can answer.

### Changed

- The command line and the extension share one sign-in flow, so a secret is handled the same way in both.

### Security

- Tests can no longer open the real browser or read the real keyring of the machine that runs them.

## [0.1.0]

The first version: add, draft, show, edit, approve, publish, retry, cancel, resolve and accept, from the
command line or an MCP agent, for YouTube, Instagram, TikTok, Facebook, Pinterest and a local export.
