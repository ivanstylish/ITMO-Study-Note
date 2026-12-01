# OS Lab 3 · VTPC / LRU

在 Linux 用户态用 C 实现文件块缓存动态库 `libvtpc.so`。默认块大小 4096 B，容量 64 块，采用按需加载、LRU 淘汰和延迟写回。测试与图遍历负载链接同一个库。

| 来源 | 核对结果 |
|---|---|
| 教师已确认 | VTPC，LRU 变体 |
| 课程模板 | `vtpc_open(path, mode, access)`，其余五个接口签名见 `lib/vtpc.h`。README 使用一参数举例，模板和测试实际传三个参数 |
| 构建 | 保留官方 `lib/`、`test/` 布局与原始测试。将模板的 `STATIC` 改为任务要求的 `SHARED` |
| 编号 | 本项目按已选课内编号 Linux LNX-3、本学期第 3 个实验登记。上游 VTPC README 标题仍写基础轨道实验 2 |
| 性能负载 | 已确认使用 Lab 1 `intro-exp` 的链式图遍历，数组版的 150 次实测均使用该负载 |

来源见 [VTPC 任务](https://github.com/secs-dev/os-course/blob/main/lab/vtpc/README.md)、[官方头文件](https://github.com/secs-dev/os-course/blob/main/lab/vtpc/lib/vtpc.h)、[Intro Exp](https://github.com/secs-dev/os-course/tree/main/lab/intro-exp) 和 [报告规范](https://github.com/secs-dev/os-course/blob/main/doc/report.md)。

## 在 VS Code 中运行

在 Windows 版 VS Code 中用 **文件 → 从文件打开工作区** 打开本目录的 `VTPC.code-workspace`。按 **Ctrl+Shift+B**，或用 **Tasks: Run Task** 选择 **VTPC: Build and run LRU demo**。任务调用本机 WSL 的 `Ubuntu-Recovery` 和 GCC，测试文件建在支持 `O_DIRECT` 的 Ubuntu 家目录。外层 `Study-Note` 的默认任务会用 Windows `clang++.exe` 单独编译当前文件，因此运行此实验请使用专用工作区。

要让 IntelliSense 使用 Linux 系统头文件，安装微软的 **WSL** 扩展后，执行 **WSL: Reopen Folder in WSL**，在 WSL 窗口启用 C/C++ 扩展。项目已配置 `/usr/bin/gcc` 和 Linux IntelliSense。在 WSL 窗口同样用 **Ctrl+Shift+B** 运行。需要跑全部测试和性能对照时，从 **Tasks: Run Task** 选择 **VTPC: Run all tests and Intro Exp benchmark**。

## 构建和验证

WSL 中也可以用 `bash /mnt/d/Study-Note/OperatingSystem/Lab/lab3-vtpc-lru/run_wsl.sh` 一次构建、验证并测量。脚本优先使用 CMake，缺少 CMake 时用已有的 C/C++ 编译器直接构建同一套源码。它在 Linux 家目录工作，将日志复制到项目 `results/wsl-*`。这一入口默认使用 1 MiB 大工作集和每组 5 轮。追加 `--large-size 10M` 可改用 10 MiB。

缺少 CMake 时脚本直接编译同一套源码，四组回归与三组课程测试仍照常执行。Release 阶段用 `strace` 核查 Direct I/O。ASan/UBSan 阶段仍执行 Direct I/O 功能测试，通过 `--skip-trace` 省略重复的系统调用跟踪。

演示任务使用 Ubuntu 家目录下支持 `O_DIRECT` 的文件系统和 GCC。完整任务另需 C++ 编译器、Python 3 和 `strace`。下面的手动命令适用于已安装 Clang/Clang++ 和 CMake 3.20+ 的环境。

```bash
cp -r /mnt/d/Study-Note/OperatingSystem/Lab/lab3-vtpc-lru ~/lab3-vtpc-lru
cd ~/lab3-vtpc-lru
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++
cmake --build build -j
python3 tests/run_checks.py --build build --output results/functional/linux-release

cmake -S . -B build-asan -DCMAKE_BUILD_TYPE=Asan -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++
cmake --build build-asan -j
python3 tests/run_checks.py --build build-asan --output results/functional/linux-asan --skip-trace
```

`build/lib/libvtpc.so` 是动态库。单跑自编测试可用 `ctest --test-dir build --output-on-failure -V`。综合脚本额外运行官方 `test_basic`、`test_seq`、`test_random`，并保存窄范围的 `strace`。官方测试固定使用 `/tmp/a` 和 `/tmp/b`，综合脚本在任一路径已被占用时会停止官方测试。每次复跑传入新的输出目录。

### 在 VS Code 里单步调试

在 Ubuntu 终端运行下面的命令，从正确的 Linux 环境打开实验目录。左下角应显示 **WSL: Ubuntu-Recovery**。

```bash
cd /mnt/d/Study-Note/OperatingSystem/Lab/lab3-vtpc-lru
code .
```

在 Windows 端启用 VS Code 的 WSL 扩展，在打开的 WSL 窗口启用 C/C++ 扩展。Ubuntu 调试器需要 `gdb`，可用 `command -v gdb` 检查，缺少时运行 `sudo apt install gdb`。

在运行和调试面板选择 **VTPC: Debug LRU (WSL)**，按 **F5**。配置会先生成带调试符号的 Linux 测试程序，再以三个缓存块运行 `lru` 用例。默认停在 `main`，可以在 `lib/vtpc.c` 的 `get_block` 或 `make_mru` 上设置断点，再按 **F5** 继续。测试文件位于 Ubuntu 家目录，以便使用 `O_DIRECT`。

俄语报告已采用[数组版实测数据](results/wsl-20261128-105635-732/performance/summary.csv)。两版各 150 次测量，逐次对应的最终文件哈希、访问节点数和缓存计数一致。10 个场景与缓存状态组合中的耗时中位数均为 libc < VTPC < 无自定义缓存的 Direct I/O。[数组版完整日志](results/wsl-20261128-105635-732/run.log) · [双向链表版历史数据](results/wsl-20261128-010936-785/performance/summary.csv)

## 接口

| API | 行为 |
|---|---|
| `vtpc_open(path, mode, access)` | 打开普通文件并返回绑定句柄，同一个 inode 的句柄共享数据与文件大小 |
| `vtpc_close(fd)` | 可写句柄关闭前回写所属文件脏块。回写失败时保留句柄与剩余脏块供重试 |
| `vtpc_read(fd, buf, count)` | 从当前偏移读字节。EOF 返回 0，成功后按已处理字节推进偏移 |
| `vtpc_write(fd, buf, count)` | 写入缓存并标脏。按需保留原块内容，允许越过 EOF 形成空洞 |
| `vtpc_lseek(fd, offset, whence)` | 支持 `SEEK_SET`、`SEEK_CUR` 和 `SEEK_END` |
| `vtpc_fsync(fd)` | 回写文件所属脏块并调用内核 `fsync` |

示例调用顺序为 `vtpc_open(path, O_RDWR | O_CREAT, 0600)` → `vtpc_write` → `vtpc_lseek(fd, 0, SEEK_SET)` → `vtpc_read` → `vtpc_fsync` → `vtpc_close`。调用方需检查每个返回值。错误一般返回 `-1` 并设置 `errno`。一次跨块操作已完成部分传输后遇错时，返回已完成的字节数。

## 数据路径

答辩先看 `get_block` 和 `make_mru`。这两个函数涵盖查找、移到最新和淘汰最旧。`vtpc_read` 和 `vtpc_write` 负责把跨块请求拆开，`load_block` 和 `flush_block` 负责 Direct I/O。

1. API 用 VTPC 句柄的逻辑偏移计算块起点和块内偏移。文件状态由 `(st_dev, st_ino)` 识别。各句柄偏移独立。
2. 缓存数组按最近访问时间排序。索引 0 最新，索引 `used - 1` 最旧。命中后 `make_mru` 把该条元数据移到 0，其他条目保持相对顺序。块数据留在原来的对齐缓冲区。
3. 未命中时按需用对齐的 `pread` 读入，完整块写入可以跳过读取。缓存满时选择数组最后一项。脏块先用对齐的 `pwrite` 回写，末块用 `ftruncate` 恢复逻辑 EOF。回写失败时保留原块和脏标志。
4. 底层文件以 `O_DIRECT` 打开。优先用 `statx` 检查对齐，缺少信息时用 4096 B 发起真实 Direct I/O。错误直接返回。块有效范围由块起点、逻辑 EOF 与实际已落入文件的字节范围计算。

查找和移动数组元数据的最坏复杂度均为 O(n)，选择淘汰对象为 O(1)。统计按访问的块记数，一个跨两块的 API 调用记两次。用 `VTPC_CACHE_BLOCKS` 设置容量 1–4096，默认 64，首个活跃句柄初始化时读取。统计跨打开周期累积。最后一个同 inode 的句柄关闭后释放该文件缓存。

支持单进程单线程、普通本地文件与常用访问、创建、截断和追加标志。缓存活动期间应通过 VTPC 操作文件数据。应用避免通过原始系统调用、mmap 或其他进程修改同 inode，也应避免对底层描述符直接调用 `close` 或 `dup`。`O_WRONLY` 写入已有块的未覆盖区域需要获得原内容，于缓存未命中时尝试打开该 inode 的只读描述符，因此可能返回权限错误。`vtpc_close` 刷出用户态数据，要求持久性时应调用 `vtpc_fsync`。系统文件页缓存之外的存储缓存仍可能参与。

## 两套测试和 Lab 1 对照

| 目录 | 用途 | 入口 |
|---|---|---|
| `test/` | 学校官方功能测试。覆盖基础接口、顺序和随机操作 | `test_basic.cpp`、`test_seq.cpp`、`test_random.cpp` |
| `tests/` | 项目补充回归。覆盖 API、LRU、脏块回写失败重试和 Direct I/O | `vtpc_checks.c`、`run_checks.py` |
| `benchmark/` | Lab 1 `intro-exp` 性能对比。同一图遍历的普通 I/O、Direct I/O、VTPC 三种模式 | `graph_traverse.c`、`graph_traverse_vtpc.c`、`run_benchmark.py` |

## 性能实验

```bash
python3 benchmark/run_benchmark.py --build build --output results/performance/linux-release
```

用 `--large-size 1M --runs 1 --state warm` 快速验证流程。正式默认每组 5 次，10 MiB 大文件与 128 KiB 小文件，种子 427。按三组轮换顺序运行，写模式计入三组共同的最终 `fsync`。脚本验证遍历顶点数，并对三组比较最终文件 SHA-256。

| 组 | 实现 |
|---|---|
| libc | 未修改的 `graph_traverse.c`，普通系统 I/O |
| direct | 同一程序使用 `--no-cache`，Linux 下用 `O_DIRECT` 和单块对齐工作缓冲区 |
| vtpc | 同一遍历逻辑接入 `libvtpc.so` |

脚本保存环境、数据生成日志、逐次 CSV、遍历日志及统计 CSV。热态预读文件，冷态请求 `POSIX_FADV_DONTNEED`，结果标记为 `cold-advised`。四次重复场景中原程序每一遍都关闭文件，因此该场景测量多次遍历与每一遍内部复用。

## 报告与答辩

- [俄语 PDF 报告](docs/report3%20OS-VTPC.pdf) 和 [Typst 源稿](docs/report_RU.typ)
- [中俄答辩稿](docs/defense_RU_ZH.md) 和 [阶段学习笔记](docs/learning_notes.md)
- `test/` 为学校对照测试，`tests/` 为本地回归与 syscall 验证，`benchmark/` 为独立负载模块。

生成带 Linux 数据的报告时，`performance` 指向相对于项目根目录的性能运行目录，`functional` 指向同一构建的正式功能结果目录。

```bash
typst compile --root . --input performance=results/performance/linux-release \
  --input functional=results/functional/linux-release docs/report_RU.typ docs/report_RU.pdf
```
