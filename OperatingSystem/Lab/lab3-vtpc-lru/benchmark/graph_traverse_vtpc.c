#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <unistd.h>

#include "vtpc.h"
#include "vtpc_stats.h"

typedef struct {
  int fd;
  off_t size;
} GraphFile;

static int graph_open(GraphFile* file, const char* path, int writing,
                      int no_cache) {
  if (no_cache) {
    errno = EINVAL;
    return -1;
  }
  file->fd = vtpc_open(path, writing ? O_RDWR : O_RDONLY, 0);
  if (file->fd < 0) {
    return -1;
  }
  file->size = vtpc_lseek(file->fd, 0, SEEK_END);
  if (file->size < 0) {
    int error = errno;
    vtpc_close(file->fd);
    errno = error;
    return -1;
  }
  return 0;
}

static int graph_close(GraphFile* file) {
  return vtpc_close(file->fd);
}

static int graph_read(GraphFile* file, off_t offset, void* buf, size_t count) {
  if (vtpc_lseek(file->fd, offset, SEEK_SET) < 0) {
    return -1;
  }
  ssize_t read_bytes = vtpc_read(file->fd, buf, count);
  if (read_bytes == (ssize_t)count) {
    return 0;
  }
  if (read_bytes >= 0) {
    errno = EIO;
  }
  return -1;
}

static int graph_write(GraphFile* file, off_t offset, const void* buf,
                       size_t count) {
  if (vtpc_lseek(file->fd, offset, SEEK_SET) < 0) {
    return -1;
  }
  ssize_t written = vtpc_write(file->fd, buf, count);
  if (written == (ssize_t)count) {
    return 0;
  }
  if (written >= 0) {
    errno = EIO;
  }
  return -1;
}

/* Reuse the original traversal and CLI with this file I/O implementation. */
#define GRAPH_IO_H
#define main graph_main
#include "graph_traverse.c"
#undef main

int main(int argc, char** argv) {
  int result = graph_main(argc, argv);
  struct vtpc_stats stats = vtpc_get_stats();
  fprintf(stderr, "VTPC_STATS %" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 "\n",
          stats.hits, stats.misses, stats.evictions, stats.writebacks);
  return result;
}
