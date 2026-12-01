#define _GNU_SOURCE
#include "vtpc.h"
#include "vtpc_stats.h"

#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <unistd.h>

enum { BLOCK = 4096 };

#define CHECK(expression)                                                   \
  do {                                                                      \
    if (!(expression)) {                                                    \
      fprintf(stderr, "%s:%d: %s (errno=%d)\n", __FILE__, __LINE__,          \
              #expression, errno);                                          \
      exit(EXIT_FAILURE);                                                   \
    }                                                                       \
  } while (0)

static void seed(const char* path, size_t size) {
  int fd = open(path, O_CREAT | O_TRUNC | O_WRONLY, 0600);
  CHECK(fd >= 0);
  unsigned char bytes[BLOCK];
  for (size_t i = 0; i < sizeof(bytes); ++i) {
    bytes[i] = (unsigned char)(i % 251);
  }
  while (size) {
    size_t count = size < BLOCK ? size : BLOCK;
    CHECK(write(fd, bytes, count) == (ssize_t)count);
    size -= count;
  }
  CHECK(fsync(fd) == 0);
  CHECK(close(fd) == 0);
}

static void compare_disk(const char* a, const char* b) {
  int first = open(a, O_RDONLY);
  int second = open(b, O_RDONLY);
  CHECK(first >= 0 && second >= 0);
  struct stat st_a, st_b;
  CHECK(fstat(first, &st_a) == 0 && fstat(second, &st_b) == 0);
  CHECK(st_a.st_size == st_b.st_size);
  unsigned char left[BLOCK], right[BLOCK];
  ssize_t count;
  do {
    count = read(first, left, sizeof(left));
    CHECK(count >= 0 && read(second, right, sizeof(right)) == count);
    CHECK(memcmp(left, right, (size_t)count) == 0);
  } while (count);
  CHECK(close(first) == 0 && close(second) == 0);
}

static void parity(const char* a, const char* b) {
  seed(a, BLOCK + 11);
  seed(b, BLOCK + 11);
  int libc = open(a, O_RDWR);
  int vtpc = vtpc_open(b, O_RDWR, 0);
  CHECK(libc >= 0 && vtpc >= 0);
  unsigned char left[BLOCK + 19], right[BLOCK + 19];
  CHECK(lseek(libc, BLOCK - 3, SEEK_SET) == BLOCK - 3);
  CHECK(vtpc_lseek(vtpc, BLOCK - 3, SEEK_SET) == BLOCK - 3);
  CHECK(read(libc, left + 1, 33) == 14);
  CHECK(vtpc_read(vtpc, right + 1, 33) == 14);
  CHECK(memcmp(left + 1, right + 1, 14) == 0);
  CHECK(read(libc, left, 1) == 0 && vtpc_read(vtpc, right, 1) == 0);
  memset(left, 0x5e, sizeof(left));
  CHECK(lseek(libc, BLOCK - 7, SEEK_SET) == BLOCK - 7);
  CHECK(vtpc_lseek(vtpc, BLOCK - 7, SEEK_SET) == BLOCK - 7);
  CHECK(write(libc, left + 1, 27) == 27 && vtpc_write(vtpc, left + 1, 27) == 27);
  CHECK(lseek(libc, 0, SEEK_CUR) == vtpc_lseek(vtpc, 0, SEEK_CUR));
  CHECK(lseek(libc, 4 * BLOCK + 3, SEEK_SET) == 4 * BLOCK + 3);
  CHECK(vtpc_lseek(vtpc, 4 * BLOCK + 3, SEEK_SET) == 4 * BLOCK + 3);
  CHECK(write(libc, left + 1, 17) == 17 && vtpc_write(vtpc, left + 1, 17) == 17);
  CHECK(lseek(libc, -BLOCK, SEEK_END) == vtpc_lseek(vtpc, -BLOCK, SEEK_END));
  CHECK(read(libc, left, BLOCK) == BLOCK && vtpc_read(vtpc, right, BLOCK) == BLOCK);
  CHECK(memcmp(left, right, BLOCK) == 0);
  CHECK(vtpc_lseek(vtpc, 0, SEEK_END) == 4 * BLOCK + 20);
  CHECK(fsync(libc) == 0 && vtpc_fsync(vtpc) == 0);
  compare_disk(a, b);
  CHECK(close(libc) == 0 && vtpc_close(vtpc) == 0);
}

static void api(const char* a, const char* b) {
  char value;
  CHECK(vtpc_open(a, O_RDONLY, 0) == -1 && errno == ENOENT);
  CHECK(vtpc_read(-1, &value, 1) == -1 && errno == EBADF);
  CHECK(vtpc_write(-1, &value, 1) == -1 && errno == EBADF);
  CHECK(vtpc_fsync(-1) == -1 && errno == EBADF);
  CHECK(vtpc_close(-1) == -1 && errno == EBADF);
  CHECK(vtpc_lseek(-1, 0, SEEK_SET) == -1 && errno == EBADF);
  int writer = vtpc_open(a, O_CREAT | O_RDWR | O_EXCL, 0600);
  CHECK(writer >= 0);
  CHECK(vtpc_read(writer, &value, 1) == 0);
  CHECK(vtpc_open(a, O_CREAT | O_RDWR | O_EXCL, 0600) == -1 && errno == EEXIST);
  CHECK(link(a, b) == 0);
  int reader = vtpc_open(b, O_RDONLY, 0);
  CHECK(reader >= 0 && reader != writer);
  CHECK(vtpc_write(writer, "ab", 2) == 2);
  CHECK(vtpc_read(reader, &value, 1) == 1 && value == 'a');
  CHECK(vtpc_lseek(writer, 0, SEEK_CUR) == 2);
  CHECK(vtpc_lseek(reader, 0, SEEK_CUR) == 1);
  CHECK(vtpc_write(reader, "x", 1) == -1 && errno == EBADF);
  CHECK(vtpc_lseek(reader, -1, SEEK_SET) == -1 && errno == EINVAL);
  CHECK(vtpc_lseek(reader, INT64_MAX, SEEK_CUR) == -1 && errno == EOVERFLOW);
  CHECK(vtpc_lseek(reader, 0, -1) == -1 && errno == EINVAL);
  CHECK(vtpc_lseek(reader, 0, SEEK_CUR) == 1);
  CHECK(vtpc_read(reader, NULL, 0) == 0);
  int append = vtpc_open(a, O_WRONLY | O_APPEND, 0);
  CHECK(append >= 0 && vtpc_lseek(append, 0, SEEK_SET) == 0);
  CHECK(vtpc_read(append, &value, 1) == -1 && errno == EBADF);
  CHECK(vtpc_write(append, "c", 1) == 1);
  CHECK(vtpc_lseek(append, 0, SEEK_CUR) == 3);
  CHECK(vtpc_fsync(reader) == 0);
  CHECK(vtpc_close(writer) == 0 && vtpc_close(reader) == 0);
  CHECK(vtpc_close(append) == 0);
  append = vtpc_open(a, O_WRONLY, 0);
  CHECK(append >= 0 && vtpc_lseek(append, 1, SEEK_SET) == 1);
  CHECK(vtpc_write(append, "X", 1) == 1 && vtpc_close(append) == 0);
  reader = vtpc_open(b, O_RDONLY, 0);
  char changed[3];
  CHECK(reader >= 0 && vtpc_read(reader, changed, 3) == 3);
  CHECK(memcmp(changed, "aXc", 3) == 0);
  writer = vtpc_open(a, O_WRONLY | O_TRUNC, 0);
  CHECK(writer >= 0 && vtpc_lseek(reader, 0, SEEK_END) == 0);
  CHECK(vtpc_read(reader, &value, 1) == 0 && vtpc_close(writer) == 0);
  CHECK(vtpc_close(reader) == 0);
  CHECK(unlink(b) == 0);
  parity(a, b);
  reader = vtpc_open(a, O_RDONLY, 0);
  writer = vtpc_open(b, O_RDWR, 0);
  CHECK(reader >= 0 && writer >= 0);
  CHECK(vtpc_write(writer, "!", 1) == 1);
  CHECK(vtpc_read(reader, &value, 1) == 1 && value == 0);
  CHECK(vtpc_close(writer) == 0);
  int reused = vtpc_open(b, O_RDONLY, 0);
  CHECK(reused >= 0);
  CHECK(vtpc_read(reused, &value, 1) == 1 && value == '!');
  CHECK(vtpc_close(reused) == 0 && vtpc_close(reader) == 0);
  for (int i = 0; i < 32; ++i) {
    reader = vtpc_open(a, O_RDONLY, 0);
    CHECK(reader >= 0 && vtpc_close(reader) == 0);
  }
  CHECK(chmod(a, 0000) == 0);
  if (geteuid() != 0) {
    int plain = open(a, O_RDWR);
    CHECK(plain == -1 && errno == EACCES);
    CHECK(vtpc_open(a, O_RDWR, 0) == -1 && errno == EACCES);
  } else {
    puts("Permissions assertion skipped under root.");
  }
  CHECK(chmod(a, 0600) == 0);
}

static void touch(int fd, off_t block) {
  unsigned char value;
  CHECK(vtpc_lseek(fd, block * BLOCK + 19, SEEK_SET) == block * BLOCK + 19);
  CHECK(vtpc_read(fd, &value, 1) == 1 && value == 19);
}

static void lru(const char* a) {
  seed(a, 5 * BLOCK);
  int fd = vtpc_open(a, O_RDONLY, 0);
  CHECK(fd >= 0);
  const int sequence[] = {1, 2, 3, 1, 4};
  for (size_t i = 0; i < sizeof(sequence) / sizeof(sequence[0]); ++i) {
    touch(fd, sequence[i]);
  }
  struct vtpc_stats measured = vtpc_get_stats();
  CHECK(measured.hits == 1 && measured.misses == 4 && measured.evictions == 1);
  CHECK(measured.writebacks == 0);
  touch(fd, 1);
  touch(fd, 3);
  touch(fd, 4);
  CHECK(vtpc_get_stats().hits == 4);
  touch(fd, 2);
  CHECK(vtpc_get_stats().misses == 5);
  CHECK(vtpc_close(fd) == 0);
  puts("1,2,3,1,4: block 2 evicted; hits=1 misses=4 evictions=1 hit_rate=20%");
}

static void retry(const char* a) {
  seed(a, 3 * BLOCK);
  int fd = vtpc_open(a, O_RDWR, 0);
  CHECK(fd >= 0 && vtpc_lseek(fd, BLOCK + 9, SEEK_SET) == BLOCK + 9);
  CHECK(vtpc_write(fd, "Z", 1) == 1);
  struct rlimit original;
  CHECK(getrlimit(RLIMIT_FSIZE, &original) == 0);
  struct rlimit blocked = original;
  blocked.rlim_cur = BLOCK;
  CHECK(signal(SIGXFSZ, SIG_IGN) != SIG_ERR);
  CHECK(setrlimit(RLIMIT_FSIZE, &blocked) == 0);
  CHECK(vtpc_fsync(fd) == -1 && errno == EFBIG);
  CHECK(vtpc_close(fd) == -1 && errno == EFBIG);
  CHECK(vtpc_lseek(fd, 0, SEEK_SET) == 0);
  char value;
  CHECK(vtpc_read(fd, &value, 1) == -1 && errno == EFBIG);
  CHECK(vtpc_lseek(fd, 0, SEEK_CUR) == 0);
  CHECK(vtpc_get_stats().evictions == 0 && vtpc_get_stats().writebacks == 0);
  CHECK(setrlimit(RLIMIT_FSIZE, &original) == 0);
  touch(fd, 0);
  CHECK(vtpc_get_stats().evictions == 1 && vtpc_get_stats().writebacks == 1);
  int raw = open(a, O_RDONLY);
  CHECK(raw >= 0 && pread(raw, &value, 1, BLOCK + 9) == 1 && value == 'Z');
  CHECK(close(raw) == 0 && vtpc_close(fd) == 0);
}

static void direct(const char* a) {
  seed(a, 2 * BLOCK);
  int fd = vtpc_open(a, O_RDWR, 0);
  CHECK(fd >= 0);
  int flags = fcntl(fd, F_GETFL);
  CHECK(flags >= 0 && (flags & O_DIRECT) != 0);
  touch(fd, 0);
  touch(fd, 0);
  CHECK(vtpc_lseek(fd, 19, SEEK_SET) == 19 && vtpc_write(fd, "D", 1) == 1);
  touch(fd, 1);
  CHECK(vtpc_lseek(fd, 2 * BLOCK + 5, SEEK_SET) == 2 * BLOCK + 5);
  CHECK(vtpc_write(fd, "E", 1) == 1 && vtpc_fsync(fd) == 0);
  struct stat st;
  CHECK(fstat(fd, &st) == 0 && st.st_size == 2 * BLOCK + 6);
  CHECK(vtpc_close(fd) == 0);
  struct vtpc_stats measured = vtpc_get_stats();
  CHECK(measured.hits == 2 && measured.misses == 3);
  CHECK(measured.evictions == 2 && measured.writebacks == 2);
}

int main(int argc, char** argv) {
  CHECK(argc == 2);
  char directory[] = "vtpc-check-XXXXXX";
  CHECK(mkdtemp(directory) != NULL);
  char a[sizeof(directory) + 3], b[sizeof(directory) + 3];
  snprintf(a, sizeof(a), "%s/a", directory);
  snprintf(b, sizeof(b), "%s/b", directory);
  if (strcmp(argv[1], "api") == 0) {
    api(a, b);
    CHECK(unlink(b) == 0);
  } else if (strcmp(argv[1], "lru") == 0) {
    lru(a);
  } else if (strcmp(argv[1], "retry") == 0) {
    retry(a);
  } else {
    CHECK(strcmp(argv[1], "direct") == 0);
    direct(a);
  }
  CHECK(unlink(a) == 0 && rmdir(directory) == 0);
  printf("PASS %s\n", argv[1]);
  return 0;
}
