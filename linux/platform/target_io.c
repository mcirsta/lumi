/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "target_io.h"
#include <stdbool.h>
#include <dirent.h>
#include <unistd.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <string.h>
#include <sys/ioctl.h>

int InspectWritableTarget(int fd, uint64_t device, WRITABLE_TARGET* target)
{
	memset(target, 0, sizeof(*target));
	const int flags = fcntl(fd, F_GETFL);
	if (flags < 0 || fstat(fd, &target->info) != 0)
		return errno;
	const bool block = device != 0;
	const bool expected_type = block ? S_ISBLK(target->info.st_mode) : S_ISREG(target->info.st_mode);
	if (!expected_type)
		return ENOTSUP;
	const bool writable = (flags & O_ACCMODE) == O_RDWR;
	// Linux pwrite with O_APPEND ignores the supplied offset.
	const bool incompatible_flags = (flags & (O_APPEND | O_DIRECT | O_PATH)) != 0;
	if (!writable || incompatible_flags)
		return EINVAL;
	if (!block) {
		if (target->info.st_size < 0)
			return ESTALE;
		target->size = (uint64_t)target->info.st_size;
		return 0;
	}
	if ((uint64_t)target->info.st_rdev != device)
		return ESTALE;
	int read_only = 1, sector = 0, physical_sector = 0;
	if (ioctl(fd, BLKGETSIZE64, &target->size) != 0 || ioctl(fd, BLKSSZGET, &sector) != 0)
		return errno;
	if (ioctl(fd, BLKPBSZGET, &physical_sector) != 0 || ioctl(fd, BLKROGET, &read_only) != 0)
		return errno;
	if (read_only)
		return EROFS;
	if (sector <= 0 || physical_sector < sector)
		return EINVAL;
	target->sector_size = (unsigned)sector;
	target->physical_sector_size = (unsigned)physical_sector;
	return 0;
}

int DropTargetCache(int fd, uint64_t offset, uint64_t length)
{
	struct stat info;

	if (fstat(fd, &info) != 0)
		return errno;
	if (S_ISBLK(info.st_mode))
		return ioctl(fd, BLKFLSBUF, 0) == 0 ? 0 : errno;
	if (!S_ISREG(info.st_mode))
		return ENOTSUP;
	const bool addressable = offset <= INT64_MAX && length <= INT64_MAX - offset;
	if (!addressable)
		return EOVERFLOW;
	return posix_fadvise(fd, (off_t)offset, (off_t)length, POSIX_FADV_DONTNEED);
}

int ReadExactlyAt(int fd, void* buffer, size_t size, uint64_t offset, target_cancelled_t cancelled)
{
	uint8_t* bytes = buffer;
	size_t done = 0;

	while (done < size) {
		if (cancelled != NULL && cancelled())
			return ECANCELED;
		const ssize_t count = pread(fd, bytes + done, size - done, (off_t)(offset + done));
		if (count < 0 && errno == EINTR)
			continue;
		if (count <= 0)
			return count < 0 ? errno : EIO;
		done += (size_t)count;
	}
	return 0;
}

int WriteExactlyAt(int fd, const void* buffer, size_t size, uint64_t offset,
	target_cancelled_t cancelled, uint64_t* written)
{
	const uint8_t* bytes = buffer;
	size_t done = 0;

	while (done < size) {
		if (cancelled != NULL && cancelled())
			return ECANCELED;
		const ssize_t count = pwrite(fd, bytes + done, size - done, (off_t)(offset + done));
		if (count < 0 && errno == EINTR)
			continue;
		if (count <= 0)
			return count < 0 ? errno : EIO;
		done += (size_t)count;
		if (written != NULL)
			*written += (uint64_t)count;
	}
	return 0;
}

int SyncDescriptor(int fd)
{
	while (fsync(fd) != 0) {
		if (errno != EINTR)
			return errno;
	}
	return 0;
}

enum { TARGET_WRITEBACK_WINDOW_BYTES = 32 * 1024 * 1024 };

int AdvanceTargetWriteback(int fd, TARGET_WRITEBACK* writeback, uint64_t end)
{
	const unsigned wait_flags = SYNC_FILE_RANGE_WAIT_BEFORE | SYNC_FILE_RANGE_WRITE | SYNC_FILE_RANGE_WAIT_AFTER;

	if (writeback->disabled || end < writeback->submitted)
		return 0;
	while (end - writeback->submitted >= TARGET_WRITEBACK_WINDOW_BYTES) {
		const uint64_t window = writeback->submitted;
		if (sync_file_range(fd, (off_t)window, TARGET_WRITEBACK_WINDOW_BYTES, SYNC_FILE_RANGE_WRITE) != 0) {
			const bool unsupported = errno == EINVAL || errno == ENOSYS || errno == EOPNOTSUPP || errno == ESPIPE;
			if (!unsupported)
				return errno;
			writeback->disabled = true; // The final fsync alone still flushes this target.
			return 0;
		}
		writeback->submitted += TARGET_WRITEBACK_WINDOW_BYTES;
		const bool previous_pending = writeback->completed < window;
		if (previous_pending) {
			const uint64_t length = window - writeback->completed;
			if (sync_file_range(fd, (off_t)writeback->completed, (off_t)length, wait_flags) != 0)
				return errno;
			// Advisory: written-back pages no longer crowd out other cached data.
			(void)posix_fadvise(fd, (off_t)writeback->completed, (off_t)length, POSIX_FADV_DONTNEED);
			writeback->completed = window;
		}
	}
	return 0;
}

int CheckEmptyTargetDirectory(int root)
{
	int fd = openat(root, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	int error = 0;
	DIR* directory;
	struct dirent* entry;

	if (fd < 0)
		return errno;
	directory = fdopendir(fd);
	if (directory == NULL) {
		error = errno;
		close(fd);
		return error;
	}
	errno = 0;
	while ((entry = readdir(directory)) != NULL) {
		if (strcmp(entry->d_name, ".") != 0 && strcmp(entry->d_name, "..") != 0) {
			error = ENOTEMPTY;
			break;
		}
	}
	if (entry == NULL && errno != 0)
		error = errno;
	if (closedir(directory) != 0 && error == 0)
		error = errno;
	return error;
}

