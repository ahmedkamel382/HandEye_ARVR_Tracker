# Opt-in standalone CMake project. NOT part of the root CMake build or CI.
# Configure with -DPython3_EXECUTABLE=<python-with-mediapipe> and
# -DHAND_COMBINED_FOREST_DIR=<folder-with-generated-C>.
cmake_minimum_required(VERSION 3.20)
project(hand_gesture_index_combined LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(NOT DEFINED Python3_EXECUTABLE)
    set(Python3_EXECUTABLE "${CMAKE_CURRENT_SOURCE_DIR}/../../../.venv/Scripts/python.exe")
endif()
if(NOT DEFINED HAND_COMBINED_FOREST_DIR OR NOT EXISTS "${HAND_COMBINED_FOREST_DIR}/main.c")
    message(FATAL_ERROR "Set -DHAND_COMBINED_FOREST_DIR to a folder containing generated main.c and tu*.c")
endif()
find_package(Python3 3.11 COMPONENTS Interpreter Development REQUIRED)

execute_process(
    COMMAND "${Python3_EXECUTABLE}" -c
        "import site; print(next(p for p in site.getsitepackages() if p.replace(chr(92), '/').endswith('/site-packages')))"
    OUTPUT_VARIABLE HAND_COMBINED_SITE_PACKAGES
    OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
execute_process(
    COMMAND "${Python3_EXECUTABLE}" -c "import sys; print(sys.base_prefix)"
    OUTPUT_VARIABLE HAND_COMBINED_PYTHON_BASE
    OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
file(TO_CMAKE_PATH "${HAND_COMBINED_SITE_PACKAGES}" HAND_COMBINED_SITE_PACKAGES)
file(TO_CMAKE_PATH "${HAND_COMBINED_PYTHON_BASE}" HAND_COMBINED_PYTHON_BASE)

file(GLOB HAND_COMBINED_FOREST_C "${HAND_COMBINED_FOREST_DIR}/tu*.c")
add_library(hand_gesture_index_combined SHARED
    src/hand_combined_tracker.cpp
    "${HAND_COMBINED_FOREST_DIR}/main.c"
    ${HAND_COMBINED_FOREST_C})

target_include_directories(hand_gesture_index_combined PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/include"
    "${HAND_COMBINED_FOREST_DIR}")

target_compile_definitions(hand_gesture_index_combined PRIVATE
    HAND_INDEX_TRACKER_BUILD
    HAND_COMBINED_PYTHON_BASE="${HAND_COMBINED_PYTHON_BASE}")
target_link_libraries(hand_gesture_index_combined PRIVATE Python3::Python)

set_target_properties(hand_gesture_index_combined PROPERTIES
    OUTPUT_NAME "hand_gesture_index_combined"
    PREFIX ""
    WINDOWS_EXPORT_ALL_SYMBOLS OFF
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin"
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin"
    ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/lib")

if(MSVC)
    target_compile_options(hand_gesture_index_combined PRIVATE /W3 /permissive- /utf-8)
else()
    target_compile_options(hand_gesture_index_combined PRIVATE -Wall -Wextra)
endif()
