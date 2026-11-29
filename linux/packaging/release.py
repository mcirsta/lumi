#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build Lumi release assets and optionally create a draft GitHub release.

Runs from a clean, pushed master checkout. It builds a /usr Release tree,
validates the staged install, then writes into <work>/assets:

  lumi-usb-<version>-x86_64.tar.gz            generic install tree (CPack)
  lumi-usb-<pkgver>-1-x86_64.pkg.tar.zst      Arch/CachyOS package (makepkg)
  lumi-usb_<debver>-1_amd64.deb               Debian 13 package (podman)
  lumi-usb-<rpmver>.x86_64.rpm                Fedora 44 package (podman)
  lumi-preview.<n>-notes.md, SHA256SUMS

The update checker only recognises the archive and Arch package names above.
Nothing is published unless --publish-draft is given, and then only as a
draft prerelease for review; publishing it and the AUR recipe stay manual.
"""
import argparse
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
PACKAGING = ROOT / "linux" / "packaging"
REPOSITORY = "mcirsta/lumi"
LIBEXEC = "lib/lumi-usb"
# Debian and Fedora builds use the distributions pinned by these images.
NATIVE_FAMILIES = {"debian": "DEB", "fedora": "RPM"}


def run(command, **options):
    print("+", " ".join(str(part) for part in command), flush=True)
    return subprocess.run([str(part) for part in command], check=True, **options)


def output(command):
    return subprocess.run([str(part) for part in command], check=True, capture_output=True,
                          text=True, cwd=ROOT).stdout.strip()


def check_checkout(tag, allow_dirty):
    branch = output(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    if branch != "master":
        sys.exit(f"Release from master, not {branch}.")
    if not allow_dirty and output(["git", "status", "--porcelain"]):
        sys.exit("The checkout has uncommitted changes; commit or stash them first.")
    run(["git", "fetch", "--quiet", "origin", "master"], cwd=ROOT)
    if output(["git", "rev-parse", "HEAD"]) != output(["git", "rev-parse", "origin/master"]):
        sys.exit("master is not the same commit as origin/master; push or pull first.")
    if output(["git", "tag", "--list", tag]) or output(["git", "ls-remote", "--tags", "origin", tag]):
        sys.exit(f"Tag {tag} already exists.")


def cmake_definitions(wimlib, syslinux6, syslinux4):
    return ["-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_INSTALL_PREFIX=/usr",
            f"-DCMAKE_INSTALL_LIBEXECDIR={LIBEXEC}", "-DBUILD_TESTING=OFF",
            f"-DRUFUS_WIMLIB_UPSTREAM={wimlib}", f"-DRUFUS_SYSLINUX_UPSTREAM={syslinux6}",
            f"-DRUFUS_SYSLINUX4_UPSTREAM={syslinux4}"]


def build_parallel(jobs):
    return ["--parallel", str(jobs)] if jobs else []


def read_versions(build):
    info = (build / "generated" / "rufus_build_info.h").read_text()
    version = re.search(r'#define RUFUS_LINUX_VERSION "([^"]+)"', info).group(1)
    revision = re.search(r"-linux-preview\.([0-9]+)$", version).group(1)
    return version, revision


def build_host(args, work, assets):
    build = work / "build"
    run(["cmake", "-S", ROOT / "linux", "-B", build,
         *cmake_definitions(args.wimlib, args.syslinux6, args.syslinux4)])
    run(["cmake", "--build", build, *build_parallel(args.jobs)])
    stage = work / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    run(["cmake", "--install", build], env={**os.environ, "DESTDIR": str(stage)})
    run(["desktop-file-validate", stage / "usr/share/applications/io.github.mcirsta.Lumi.desktop"])
    for required in ("usr/bin/lumi", f"usr/{LIBEXEC}/lumi-helper",
                     "usr/share/polkit-1/actions/io.github.mcirsta.Lumi.policy",
                     "usr/share/icons/hicolor/scalable/apps/io.github.mcirsta.Lumi.svg"):
        if not (stage / required).exists():
            sys.exit(f"The staged install is missing {required}.")
    cpack = work / "cpack"
    shutil.rmtree(cpack, ignore_errors=True)
    run(["cpack", "--config", build / "CPackConfig.cmake", "-G", "TGZ", "-B", cpack])
    for archive in cpack.glob("lumi-usb-*.tar.gz*"):  # Leaves CPack's working tree behind.
        shutil.copy(archive, assets / archive.name)
    if shutil.which("makepkg"):
        arch = work / "arch"
        shutil.rmtree(arch, ignore_errors=True)
        arch.mkdir()
        shutil.copy(build / "PKGBUILD", arch / "PKGBUILD")
        run(["makepkg", "--noconfirm", "--force"], cwd=arch, env={**os.environ, "PKGDEST": str(assets)})
    else:
        print("makepkg is not available; skipping the Arch package.")
    return build


def build_native(args, work, assets, family, generator):
    image = f"lumi-usb-build-{family}"
    run(["podman", "build", "-t", image, "-f", PACKAGING / f"Containerfile.{family}", PACKAGING])
    out = work / f"native-{family}"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    definitions = cmake_definitions("/deps/wimlib", "/deps/syslinux6", "/deps/syslinux4")
    parallel = f"--parallel {args.jobs}" if args.jobs else ""
    script = (f"cmake -S /src/linux -B /tmp/build {' '.join(definitions)} && "
              f"cmake --build /tmp/build {parallel} && "
              f"cpack --config /tmp/build/CPackConfig.cmake -G {generator} -B /out")
    run(["podman", "run", "--rm",
         "-v", f"{ROOT}:/src:ro", "-v", f"{args.wimlib}:/deps/wimlib:ro",
         "-v", f"{args.syslinux6}:/deps/syslinux6:ro", "-v", f"{args.syslinux4}:/deps/syslinux4:ro",
         "-v", f"{out}:/out:Z", image, "sh", "-c", script])
    for package in list(out.glob("*.deb")) + list(out.glob("*.rpm")):
        # GitHub release names replace the Debian version's tilde with a period.
        shutil.copy(package, assets / package.name.replace("~", "."))


def write_checksums(assets):
    lines = []
    for asset in sorted(assets.iterdir()):
        if asset.name == "SHA256SUMS" or not asset.is_file():
            continue
        lines.append(f"{hashlib.sha256(asset.read_bytes()).hexdigest()}  {asset.name}")
    (assets / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--wimlib", type=pathlib.Path, required=True, help="verified wimlib 1.14.5 source tree")
    parser.add_argument("--syslinux6", type=pathlib.Path, required=True, help="Syslinux 6.04-pre1 source tree")
    parser.add_argument("--syslinux4", type=pathlib.Path, required=True, help="Syslinux 4.07 source tree")
    parser.add_argument("--work", type=pathlib.Path, default=ROOT.parent / "build" / "lumi-release")
    parser.add_argument("--jobs", type=int, help="build parallelism (default: Ninja's choice)")
    parser.add_argument("--skip-native", action="store_true", help="skip the Debian and Fedora containers")
    parser.add_argument("--publish-draft", action="store_true", help="create a draft GitHub prerelease")
    parser.add_argument("--allow-dirty", action="store_true", help="build with uncommitted changes (never publishes)")
    args = parser.parse_args()
    for source in (args.wimlib, args.syslinux6, args.syslinux4):
        if not source.is_dir():
            sys.exit(f"{source} is not a directory.")
    if args.allow_dirty and args.publish_draft:
        sys.exit("A draft release needs a clean, pushed checkout.")
    work = args.work.resolve()
    assets = work / "assets"
    shutil.rmtree(assets, ignore_errors=True)
    assets.mkdir(parents=True)

    revision = re.search(r"set\(RUFUS_PREVIEW_REVISION ([0-9]+)\)",
                         (ROOT / "linux" / "CMakeLists.txt").read_text()).group(1)
    tag = f"lumi-preview.{revision}"
    check_checkout(tag, args.allow_dirty)
    build = build_host(args, work, assets)
    version, built_revision = read_versions(build)
    if built_revision != revision:
        sys.exit(f"The build reports preview {built_revision}, not {revision}.")
    if not args.skip_native:
        for family, generator in NATIVE_FAMILIES.items():
            build_native(args, work, assets, family, generator)
    notes = assets / f"{tag}-notes.md"
    shutil.copy(build / "RELEASE.md", notes)
    write_checksums(assets)
    print(f"\nLumi {version} assets in {assets}:")
    for asset in sorted(assets.iterdir()):
        print(f"  {asset.name}")

    if args.publish_draft:
        commit = output(["git", "rev-parse", "HEAD"])
        files = [asset for asset in sorted(assets.iterdir()) if asset.is_file() and asset != notes]
        run(["gh", "release", "create", tag, "--repo", REPOSITORY, "--target", commit, "--draft",
             "--prerelease", "--title", f"Lumi preview {revision}", "--notes-file", notes, *files])
        print(f"\nDraft {tag} created at {commit}. Review it on GitHub, then publish it there.")
        print("After publishing, prepare the AUR recipe from the tag archive with "
              "linux/packaging/aur/prepare.py (see linux/packaging/aur/README.md).")


if __name__ == "__main__":
    main()
