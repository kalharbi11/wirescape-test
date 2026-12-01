# SPDX-License-Identifier: GPL-3.0-only
add_executable(abi2_lfo_tests tests.cpp ../../tests/native/abi2/allocation_watch.cpp)
target_link_libraries(abi2_lfo_tests PRIVATE wirescape_sdk2)
# The test checks this folder holds no private beat_clock.h (the SDK's header is used).
target_compile_definitions(abi2_lfo_tests PRIVATE WSLFO_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}")
add_test(NAME abi2_lfo_tests COMMAND abi2_lfo_tests)
