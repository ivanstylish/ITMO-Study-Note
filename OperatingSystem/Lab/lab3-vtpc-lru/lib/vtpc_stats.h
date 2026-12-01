#pragma once

#include <stdint.h>

struct vtpc_stats {
  uint64_t hits;
  uint64_t misses;
  uint64_t evictions;
  uint64_t writebacks;
};

/* Process-lifetime counters. Snapshot before/after to measure an interval. */
struct vtpc_stats vtpc_get_stats(void);
