# Changelog

Every notable change of this add-on. Format:
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions:
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.2] - 2027-01-01

### Changed

- The core is prism-oscquery 0.8.0. What it adds is for functions and impulses,
  which the add-on does not publish: its tree, its values and its bundles are the
  same. `HOST_INFO` declares one more extension, `LISTEN_CALLS`.

## [0.1.1] - 2026-12-30

### Changed

- The core is prism-oscquery 0.7.3. What it corrects since 0.7.0 is in its client;
  the add-on is a server, whose code is the same: nothing changes in Blender.

## [0.1.0] - 2026-12-28

The first version. Tried in Blender 5.3.1 on macOS (Apple Silicon); its tests also
pass on Linux without the window. Not tried on Windows.

### Added

- Any property exposed over OSCQuery from its right-click menu, and an
  **OSCQuery** tab in the 3D view: start, stop, and the range of each address.
- Values that go both ways, follow the animation, and leave keyframes with
  **Auto Keying**.
- The core is prism-oscquery 0.7.0: a page of another site is refused.
