# Lumi

<img src="/linux/packaging/icons/lumi-128.png" alt="Lumi icon" width="96" align="right">

Lumi, the **Linux USB Media Imager**, creates bootable USB drives from ISO and
disk images on Linux. It is a native Qt6 port of [Rufus](https://rufus.ie) by
Pete Batard, keeping Rufus's familiar window, options and image handling while
using Linux services (UDisks2, polkit) to write drives.

Lumi is a preview: most of Rufus's features work, and the rest are still being
ported. See [supported media and limits](/docs/linux-support.md) for what works
today.

## Install

Download the latest preview from the [releases page](https://github.com/mcirsta/lumi/releases).
Each release provides:

- a `lumi-usb` package for Arch/CachyOS
- a generic install archive for packagers

An AUR recipe follows each release. Debian, Ubuntu and Fedora packages are not
provided; the [packaging guide](/linux/packaging/README.md#debian-ubuntu-and-fedora-native-packages)
has build recipes for distribution maintainers.

Install the package with your package manager, then start `lumi` from the
application menu or a terminal. Lumi never runs as root: it asks for
authorization through polkit only when it writes a drive.

## Build

Lumi builds with CMake and Ninja and needs Qt 6.4 or newer. The
[Linux README](/linux/README.md#build-and-test) lists the dependencies and test
setup, and the [packaging guide](/linux/packaging/README.md) covers installs and
packages.

## Relationship to Rufus

This repository is a fork of [pbatard/rufus](https://github.com/pbatard/rufus)
and tracks its releases. The Linux port lives in [`linux/`](/linux); Rufus's
portable code is shared from `src/`. Please report Lumi problems here, not to
the Rufus project.

## License

Lumi is free software under the [GNU General Public License v3](/LICENSE.txt),
like Rufus. Rufus is copyright © 2011–2026 Pete Batard.
