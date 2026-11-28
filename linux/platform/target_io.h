/* SPDX-License-Identifier: GPL-3.0-or-later */
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/stat.h>

typedef struct {
	struct stat info;
	uint64_t size;
	unsigned sector_size; /* Zero for a regular file. */
	unsigned physical_sector_size;
} WRITABLE_TARGET;

#ifdef __cplusplus
extern "C" {
#endif
/* Inspect the retained descriptor; device zero requires a regular file, otherwise
 * the exact block dev_t. Callers check expected capacity, extent and sector rules.
 * This does not acquire a claim, authorize writes or replace source/use checks. */
int InspectWritableTarget(int fd, uint64_t device, WRITABLE_TARGET* target);
/* Reopen a borrowed directory for enumeration without changing its position.
 * Returns ENOTEMPTY for any entry other than dot/dot-dot; propagates I/O errors. */
int CheckEmptyTargetDirectory(int fd);
/* Call after a successful fsync() and before a readback pass, so the pass reads
 * the medium rather than the page cache that still holds the written data.
 * Windows physical-drive I/O is unbuffered; buffered Linux block I/O is not.
 * Block devices use BLKFLSBUF, as e2fsprogs does; regular files drop the clean
 * pages of the range to be verified with POSIX_FADV_DONTNEED. Returns 0 or
 * errno; on error, do not verify. */
int DropTargetCache(int fd, uint64_t offset, uint64_t length);

/* Returns nonzero when the current operation is cancelled. */
typedef int (*target_cancelled_t)(void);

/* Positioned transfers of exactly size bytes. Retry EINTR and resume short
 * transfers; a zero-byte read or write is EIO. cancelled may be NULL and is
 * checked before each system call. *written (WriteExactlyAt) counts every byte
 * written, including on error. Return 0, ECANCELED or errno. */
int ReadExactlyAt(int fd, void* buffer, size_t size, uint64_t offset, target_cancelled_t cancelled);
int WriteExactlyAt(int fd, const void* buffer, size_t size, uint64_t offset,
	target_cancelled_t cancelled, uint64_t* written);
/* fsync, retrying EINTR. Returns 0 or errno. */
int SyncDescriptor(int fd);

/* Bounded writeback for one writer whose offsets only increase. Start both
 * fields at the first written offset; disabled is set when the target's
 * filesystem has no sync_file_range support. */
typedef struct {
	uint64_t submitted; /* End of the range handed to the kernel for writeback. */
	uint64_t completed; /* End of the range already written back and dropped. */
	bool disabled;
} TARGET_WRITEBACK;

/* Call after writing up to end. Each full window starts writeback, waits for the
 * window before it and drops its clean pages, so at most two windows stay dirty:
 * progress then follows the device and the final fsync stays short, as with the
 * unbuffered Windows writes. The final fsync remains the authoritative error
 * check. Returns 0 or errno. */
int AdvanceTargetWriteback(int fd, TARGET_WRITEBACK* writeback, uint64_t end);
#ifdef __cplusplus
}
#endif
