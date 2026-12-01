add_library(vtpc SHARED vtpc.c)
target_include_directories(vtpc PUBLIC .)
target_compile_features(vtpc PRIVATE c_std_11)
