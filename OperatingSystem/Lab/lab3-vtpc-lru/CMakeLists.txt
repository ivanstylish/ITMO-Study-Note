cmake_minimum_required(VERSION 3.20)

project(
    vtpc
    VERSION 0.1
    DESCRIPTION "VT Page Cache"
)

set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
    message(FATAL_ERROR "VTPC requires Linux and a filesystem supporting O_DIRECT")
endif()

add_compile_definitions(_FILE_OFFSET_BITS=64)
add_compile_options(-Wall -Wextra -Wpedantic)
if(CMAKE_BUILD_TYPE STREQUAL "Asan")
    add_compile_options(-g -fsanitize=address,undefined -fno-omit-frame-pointer)
    add_link_options(-fsanitize=address,undefined)
endif()

enable_testing()
add_subdirectory(lib)
add_subdirectory(test)
add_subdirectory(tests)
add_subdirectory(benchmark)
