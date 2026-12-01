#define _GNU_SOURCE
#include "vtpc.h"
#include "vtpc_stats.h"

#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { BLOCK_SIZE = 4096, DEFAULT_BLOCKS = 64, MAX_BLOCKS = 4096 };

_Static_assert(sizeof(off_t) == sizeof(int64_t), "VTPC requires 64-bit off_t");

typedef struct File {
  dev_t device;
  ino_t inode;
  off_t size;       /* Visible to all VTPC handles immediately. */
  off_t disk_size;  /* Known byte range on disk, excluding alignment padding. */
  size_t memory_align;
  size_t offset_align;
  size_t references;
  int read_fd;      /* Optional auxiliary descriptor for a write-only open. */
} File;

typedef struct Handle {
  int fd;
  int flags;
  off_t position;
  File* file;
  struct Handle* next;
} Handle;

typedef struct Block {
  File* file;
  off_t start;
  unsigned char* data;
  bool dirty;
} Block;

static Handle* handles;
static Block* cache;
static size_t capacity;
/* The used prefix runs from most recently used to least recently used. */
static size_t used;
static struct vtpc_stats stats;

struct vtpc_stats vtpc_get_stats(void) {
  return stats;
}

static int fail(int error) {
  errno = error;
  return -1;
}

static size_t minimum(size_t a, size_t b) {
  return a < b ? a : b;
}

static Handle* find_handle(int fd) {
  for (Handle* handle = handles; handle; handle = handle->next) {
    if (handle->fd == fd) {
      return handle;
    }
  }
  errno = EBADF;
  return NULL;
}

static int init_cache(void) {
  if (cache) {
    return 0;
  }
  size_t blocks = DEFAULT_BLOCKS;
  const char* setting = getenv("VTPC_CACHE_BLOCKS");
  if (setting) {
    char* end;
    errno = 0;
    unsigned long value = strtoul(setting, &end, 10);
    if (errno || end == setting || *end || value == 0 || value > MAX_BLOCKS) {
      return fail(EINVAL);
    }
    blocks = value;
  }
  cache = calloc(blocks, sizeof(*cache));
  if (!cache) {
    return -1;
  }
  capacity = blocks;
  return 0;
}

static void release_cache(void) {
  for (size_t i = 0; i < capacity; ++i) {
    free(cache[i].data);
  }
  free(cache);
  cache = NULL;
  capacity = used = 0;
}

static Block* make_mru(size_t index) {
  if (index != 0) {
    Block block = cache[index];
    memmove(cache + 1, cache, index * sizeof(*cache));
    cache[0] = block;
  }
  return &cache[0];
}

static void discard_blocks(const File* file) {
  size_t kept = 0;
  for (size_t i = 0; i < used; ++i) {
    Block block = cache[i];
    cache[i] = (Block){0};
    if (block.file == file) {
      free(block.data);
    } else {
      cache[kept++] = block;
    }
  }
  used = kept;
}

static int check_alignment(int fd, File* file) {
  /* Older kernels may omit STATX_DIOALIGN. Try 4096 in that case and
     propagate I/O errors. There is no buffered fallback. */
  file->memory_align = BLOCK_SIZE;
  file->offset_align = BLOCK_SIZE;
#if defined(STATX_DIOALIGN) && defined(AT_EMPTY_PATH)
  struct statx st;
  if (statx(fd, "", AT_EMPTY_PATH, STATX_DIOALIGN, &st) == 0 &&
      (st.stx_mask & STATX_DIOALIGN)) {
    file->memory_align = st.stx_dio_mem_align;
    file->offset_align = st.stx_dio_offset_align;
  }
#else
  (void)fd;
#endif
  if (!file->memory_align || !file->offset_align ||
      BLOCK_SIZE % file->memory_align || BLOCK_SIZE % file->offset_align) {
    return fail(EOPNOTSUPP);
  }
  return 0;
}

static int resize_file(int fd, off_t size) {
  int result;
  do {
    result = ftruncate(fd, size);
  } while (result < 0 && errno == EINTR);
  return result;
}

static int sync_file(int fd) {
  int result;
  do {
    result = fsync(fd);
  } while (result < 0 && errno == EINTR);
  return result;
}

static int file_fd(File* file, bool writing) {
  for (Handle* handle = handles; handle; handle = handle->next) {
    int mode = handle->flags & O_ACCMODE;
    if (handle->file == file &&
        (writing ? mode != O_RDONLY : mode != O_WRONLY)) {
      return handle->fd;
    }
  }
  if (writing) {
    return fail(EBADF);
  }
  if (file->read_fd < 0) {
    /* O_WRONLY permits writes without necessarily permitting the RMW read.
       Reopen this inode, not the path which may now name another file. */
    for (Handle* handle = handles; handle; handle = handle->next) {
      if (handle->file == file) {
        char path[sizeof("/proc/self/fd/") + 3 * sizeof(int)];
        snprintf(path, sizeof(path), "/proc/self/fd/%d", handle->fd);
        do {
          file->read_fd = open(path, O_RDONLY | O_DIRECT | O_CLOEXEC);
        } while (file->read_fd < 0 && errno == EINTR);
        break;
      }
    }
  }
  return file->read_fd;
}

static int transfer_block(int fd, const File* file, off_t start,
                          unsigned char* data, size_t expected, bool writing) {
  size_t done = 0;
  while (done < expected) {
    off_t position = start + (off_t)done;
    ssize_t count = writing
        ? pwrite(fd, data + done, BLOCK_SIZE - done, position)
        : pread(fd, data + done, BLOCK_SIZE - done, position);
    if (count < 0 && errno == EINTR) {
      continue;
    }
    if (count < 0) {
      return -1;
    }
    done += (size_t)count;
    /* After a partial transfer, the next request must still be aligned. */
    if (!count || (done < expected &&
                   (done % file->memory_align || done % file->offset_align))) {
      return fail(EIO);
    }
  }
  return 0;
}

static int load_block(Block* block, File* file, off_t start) {
  size_t expected = 0;
  if (start < file->disk_size) {
    off_t available = file->disk_size - start;
    expected = available < BLOCK_SIZE ? (size_t)available : BLOCK_SIZE;
    int fd = file_fd(file, false);
    if (fd < 0 ||
        transfer_block(fd, file, start, block->data, expected, false) < 0) {
      return -1;
    }
  }
  memset(block->data + expected, 0, BLOCK_SIZE - expected);
  return 0;
}

static int flush_block(Block* block) {
  if (!block->dirty) {
    return 0;
  }
  File* file = block->file;
  int fd = file_fd(file, true);
  if (fd < 0) {
    return -1;
  }
  int result = transfer_block(fd, file, block->start, block->data, BLOCK_SIZE,
                              true);
  int error = result < 0 ? errno : 0;
  off_t end = block->start + BLOCK_SIZE;
  /* A short or failed Direct I/O write may have changed part of the range.
     Trim alignment padding even on failure, while keeping the block dirty. */
  if (end > file->size && resize_file(fd, file->size) < 0 && !error) {
    error = errno;
  }
  if (error) {
    return fail(error);
  }
  off_t stored = end < file->size ? end : file->size;
  if (stored > file->disk_size) {
    file->disk_size = stored;
  }
  block->dirty = false;
  ++stats.writebacks;
  return 0;
}

static int flush_file(const File* file) {
  for (size_t i = 0; i < used; ++i) {
    if (cache[i].file == file && flush_block(&cache[i]) < 0) {
      return -1;
    }
  }
  return 0;
}

static Block* get_block(File* file, off_t start, bool overwrite) {
  for (size_t i = 0; i < used; ++i) {
    if (cache[i].file == file && cache[i].start == start) {
      ++stats.hits;
      return make_mru(i);
    }
  }
  ++stats.misses;
  if (used == capacity) {
    if (flush_block(&cache[used - 1]) < 0) {
      return NULL;
    }
    --used;
    ++stats.evictions;
  }
  Block* block = &cache[used];
  if (!block->data) {
    void* data;
    int error = posix_memalign(&data, BLOCK_SIZE, BLOCK_SIZE);
    if (error) {
      errno = error;
      return NULL;
    }
    block->data = data;
  }
  if (!overwrite && load_block(block, file, start) < 0) {
    return NULL;
  }
  block->file = file;
  block->start = start;
  ++used;
  return make_mru(used - 1);
}

int vtpc_open(const char* path, int mode, int access) {
  const int open_flags =
      O_ACCMODE | O_CREAT | O_EXCL | O_TRUNC | O_APPEND | O_CLOEXEC |
      O_NOFOLLOW | O_NONBLOCK | O_DIRECT | O_LARGEFILE;
  if ((mode & ~open_flags) || (mode & O_ACCMODE) == O_ACCMODE ||
      ((mode & O_TRUNC) && (mode & O_ACCMODE) == O_RDONLY)) {
    return fail(EINVAL);
  }
  /* Linux pwrite on an O_APPEND descriptor ignores its explicit offset.
     Apply append at the VTPC layer. Delay truncation until checks succeed. */
  int flags = (mode & ~(O_APPEND | O_TRUNC)) | O_DIRECT | O_NONBLOCK;
  int fd;
  do {
    fd = open(path, flags, (mode_t)access);
  } while (fd < 0 && errno == EINTR);
  if (fd < 0) {
    return -1;
  }
  struct stat st;
  Handle* handle = NULL;
  File* file = NULL;
  bool new_file = false;
  if (fstat(fd, &st) < 0) {
    goto error;
  }
  if (!S_ISREG(st.st_mode)) {
    errno = EINVAL;
    goto error;
  }
  handle = malloc(sizeof(*handle));
  if (!handle) {
    goto error;
  }
  for (Handle* other = handles; other; other = other->next) {
    if (other->file->device == st.st_dev && other->file->inode == st.st_ino) {
      file = other->file;
      break;
    }
  }
  if (!file) {
    file = malloc(sizeof(*file));
    if (!file) {
      goto error;
    }
    new_file = true;
    *file = (File){.device = st.st_dev,
                   .inode = st.st_ino,
                   .size = st.st_size,
                   .disk_size = st.st_size,
                   .read_fd = -1};
    if (check_alignment(fd, file) < 0) {
      goto error;
    }
  }
  if (init_cache() < 0) {
    goto error;
  }
  if (mode & O_TRUNC) {
    if (resize_file(fd, 0) < 0) {
      goto error;
    }
    discard_blocks(file);
    file->size = file->disk_size = 0;
  }
  *handle = (Handle){.fd = fd, .flags = mode, .file = file, .next = handles};
  handles = handle;
  ++file->references;
  return fd;

error:
  {
    int error = errno;
    if (new_file) {
      free(file);
    }
    free(handle);
    close(fd);
    if (!handles) {
      release_cache();
    }
    return fail(error);
  }
}

int vtpc_close(int fd) {
  Handle** link = &handles;
  while (*link && (*link)->fd != fd) {
    link = &(*link)->next;
  }
  if (!*link) {
    return fail(EBADF);
  }
  Handle* handle = *link;
  File* file = handle->file;
  if ((handle->flags & O_ACCMODE) != O_RDONLY && flush_file(file) < 0) {
    return -1;  /* The handle and dirty data remain available for retry. */
  }
  *link = handle->next;
  if (--file->references == 0) {
    discard_blocks(file);
    if (file->read_fd >= 0) {
      close(file->read_fd);
    }
    free(file);
  }
  free(handle);
  if (!handles) {
    release_cache();
  }
  return close(fd);
}

ssize_t vtpc_read(int fd, void* buf, size_t count) {
  Handle* handle = find_handle(fd);
  if (!handle || (handle->flags & O_ACCMODE) == O_WRONLY) {
    return fail(EBADF);
  }
  if (!count || handle->position >= handle->file->size) {
    return 0;
  }
  if (!buf) {
    return fail(EFAULT);
  }
  File* file = handle->file;
  count = minimum(count, (size_t)SSIZE_MAX);
  if ((uintmax_t)(file->size - handle->position) < count) {
    count = (size_t)(file->size - handle->position);
  }
  size_t done = 0;
  while (done < count) {
    size_t offset = (size_t)(handle->position % BLOCK_SIZE);
    size_t length = minimum(count - done, BLOCK_SIZE - offset);
    Block* block =
        get_block(file, handle->position - (off_t)offset, false);
    if (!block) {
      return done ? (ssize_t)done : -1;
    }
    memcpy((unsigned char*)buf + done, block->data + offset, length);
    handle->position += (off_t)length;
    done += length;
  }
  return (ssize_t)done;
}

ssize_t vtpc_write(int fd, const void* buf, size_t count) {
  Handle* handle = find_handle(fd);
  if (!handle || (handle->flags & O_ACCMODE) == O_RDONLY) {
    return fail(EBADF);
  }
  if (!count) {
    return 0;
  }
  if (!buf) {
    return fail(EFAULT);
  }
  File* file = handle->file;
  count = minimum(count, (size_t)SSIZE_MAX);
  off_t position = (handle->flags & O_APPEND) ? file->size : handle->position;
  size_t done = 0;
  while (done < count) {
    size_t offset = (size_t)(position % BLOCK_SIZE);
    off_t start = position - (off_t)offset;
    if (start > INT64_MAX - BLOCK_SIZE) {
      errno = EFBIG;
      return done ? (ssize_t)done : -1;
    }
    size_t length = minimum(count - done, BLOCK_SIZE - offset);
    Block* block = get_block(file, start, length == BLOCK_SIZE);
    if (!block) {
      return done ? (ssize_t)done : -1;
    }
    memcpy(block->data + offset, (const unsigned char*)buf + done, length);
    block->dirty = true;
    position += (off_t)length;
    handle->position = position;
    if (position > file->size) {
      file->size = position;
    }
    done += length;
  }
  return (ssize_t)done;
}

off_t vtpc_lseek(int fd, off_t offset, int whence) {
  Handle* handle = find_handle(fd);
  if (!handle) {
    return -1;
  }
  off_t base;
  switch (whence) {
    case SEEK_SET:
      base = 0;
      break;
    case SEEK_CUR:
      base = handle->position;
      break;
    case SEEK_END:
      base = handle->file->size;
      break;
    default:
      return fail(EINVAL);
  }
  if (offset < -base) {
    return fail(EINVAL);
  }
  if (offset > INT64_MAX - base) {
    return fail(EOVERFLOW);
  }
  handle->position = base + offset;
  return handle->position;
}

int vtpc_fsync(int fd) {
  Handle* handle = find_handle(fd);
  if (!handle || flush_file(handle->file) < 0) {
    return -1;
  }
  return sync_file(fd);
}
