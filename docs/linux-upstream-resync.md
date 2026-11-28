# Upstream Rufus resync: 4.16

Merged `upstream/master` at `8337c3e7` (Rufus 4.16, Build 2445, plus two
`GetFsName()`/format-output fixes) into the Linux branch at `4b23eb41`. The
previous upstream base was `18ae93bf`; the merge brings 43 upstream commits.
The two commits after the 4.16 tag (`bed2c336`) open the 4.17 development line,
so `src/rufus.rc` and the Linux version become `4.17.2447-linux-preview.49`.

The fork does not run Coverity: `.github/workflows/coverity.yml` is deleted (the
fork has no Coverity token). If upstream changes that file, resolve the
modify/delete conflict by keeping the deletion. `_coverity.cmd` stays unchanged.

Use this record for the next resync. Upstream fixes that apply cleanly to
Windows-only code can still be missing from the shared extracted files or from
a Linux implementation of the same operation. Review each upstream commit
against both.

## Conflicts and their resolution

| File | Resolution |
| --- | --- |
| `src/db.h` | Keep the moved tables; bootmgr SVN `0x70000` → `0xB0000` carried to `src/secure_boot_db.h`. |
| `src/drive.c` | Keep the shared `GetMainPartitionSize()`; cap the end at `MAX_ISO_TO_ESP_SIZE` for Write as ESP (upstream `2ea79910`). |
| `src/parser.c` | Upstream renormalized line endings; upstream file with the branch's moved-code removal reapplied. |
| `src/rufus.h` | Keep the moved definitions; add upstream `MAX_PE_SIZE`. |
| `src/rufus.c` | Keep the shared GRUB version walk; upstream `DownloadSignedFile(..., bSaveSig)` and zero-length test. |
| `src/wue.c` | Keep `WriteUnattendXml()`; port `TimeZoneKeyName` timezone (upstream `a4894e9d`). |
| `src/iso.c` | Keep the shared scanners; port the scan-time extension mask (upstream `85873804`). |
| `src/libcdio/udf/udf_file.{c,h}` | Keep the branch's bounded `offset_to_lba()`/`udf_read_block()`; it covers upstream's new descriptor bounds. |
| `src/libcdio/udf/udf_fs.c` | Upstream file (new `udf_fid_size()` bounds, volume ID fix) plus the branch's read-length, NULL-name, Latin-1 and endian changes. |

## Upstream fixes carried into shared or Linux code

- Write as ESP 1 GiB main-partition limit: `drive.c` and
  `linux/platform/partition_image.c`; covered by `test_partition_image.py`.
- Local account names allow `.` again, are trimmed, and the sanitization warning
  names the original (upstream `65f7402a`): `src/unattend.{c,h}`; covered by
  `tests/unattend/test_unattend.c`.
- Scan-time bootloader reads use the scan's ISO extension mask:
  `src/iso.c` and `src/iso_analyze.c`.
- Windows 11 26H2 has no `EFI_EX/bootmgr_EX.efi`; CA 2023 replacement keeps the
  current `bootmgr.efi` (upstream wue.c): `linux/platform/windows_bootloaders.cpp`;
  covered by `caMissingManagerKeepsCurrentLoader`.
- Embedded GRUB 2.16 `core.img`: Linux identity pins updated in
  `test_grub2_cache.cpp`, `test_raw_write_widgets.cpp`, the GRUB2 guest test and
  `probes/grub2/verify.py`. The earlier GRUB2 boot qualification used 2.14.
- libinstaller globals `syslinux_ldlinux_buf`/`uint32_t syslinux_ldlinux_len`:
  `linux/platform/syslinux_payload.cpp`.

## Build adapters

- `linux/cdio/native-warnings.patch` was rebased onto the updated libcdio and
  extended for two `rock.c` sign comparisons. The TF handler rejects records
  shorter than five bytes first, so the `size_t` cast does not change behavior.
- `HAVE_STRTOK_R` is probed for libcdio's new `portable.h` fallback.
- libcdio added `iso9660_stat_t.max_filename_size` before the variable `filename`
  tail. `linux/cdio/header_layout.h` ends the C++ fixed prefix after it and
  compares its offset (41 cases).
- Windows To Go expects `ToGo.User` to stay unchanged in the answer file.

Host-only fixes found while building with OpenSSL 4.1 and Qt 6.12 (not upstream
changes): typed `QList::append` arguments in `qt/download_provider.cpp`, and a
separately built certificate subject in `tests/secure_boot_fixture.h`. The OpenSSL
4 deprecations in `ffu_catalog.c` and `secure_boot.cpp` remain warnings there.

## Already covered by the Linux implementation

- Rock Ridge symlink escape (GHSA-w4w7-p3x2-3p83): `iso_extract.c` resolves links
  inside the image and creates outputs with `openat(..., O_EXCL | O_NOFOLLOW)`.
- ISO-9660 name and UDF read overflows: `iso_scan.c` and `iso_read.c` check
  lengths before translation and limit reads to `ISO_READ_MAX_SIZE`.
- Untrusted HTTP Content-Length: `http_download.cpp` bounds the declared and
  received size.
- md5sum case (upstream `acf7de64`): `media_integrity.cpp` does not lowercase.

## Remaining differences

- AMI UEFI NTFS driver workaround (upstream `168edf67`, `65f7402a`): Windows now
  creates contiguous NTFS files and rewrites `boot.wim` with
  `WIMLIB_WRITE_FLAG_UNSAFE_COMPACT`. Linux does neither, so it keeps runtime UEFI
  validation unsaved between sessions (upstream `a66c5ad7` now saves it).
- Downloaded boot-file TOCTOU (GHSA-hhx4-pjqh-499x): Linux caches verified bytes
  without their signature and does not re-verify them on reuse.

## Follow-up fixes

- Windows metadata and Secure Boot inspection read through a view opened with
  the scan's extension mask (`qt/image_analysis_job.cpp`), as 4.16 reads every
  post-scan file; extraction keeps its own extraction-mask view.
- WinPE loaders smaller than 64 bytes are refused, as in 4.16 `SetupWinPE`.
- Raw, compressed and zero-write verification call `DropTargetCache()` after the
  final sync, so the readback compares the medium rather than the page cache.
  Windows physical-drive handles are unbuffered; buffered Linux block I/O is not.
  Bad-block testing already used a separate `O_DIRECT` descriptor.
