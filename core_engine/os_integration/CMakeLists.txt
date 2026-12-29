cmake_minimum_required(VERSION 3.15)

# Engineer 5: OS integration & GUI. Builds on its own (like dsp_filter) so it
# never depends on the root project's OpenCV/Pybind11 setup:
#   cmake -S core_engine/os_integration -B out/build/os-debug -G Ninja
# It also works as add_subdirectory(core_engine/os_integration) from the root.
if(CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    project(HandEyeOsIntegration LANGUAGES CXX)
    include(CTest)
endif()

option(OSI_BUILD_APPS "Build the tray app and os_demo (Windows only)" ON)
option(OSI_BUILD_BENCHMARKS "Build the per-frame latency benchmark" OFF)
option(OSI_BUILD_TESTER "Build HandEyeTester.exe and its C interface DLL (Windows only)" ON)

# ---------------------------------------------------------------- portable core
add_library(os_integration STATIC
    src/types.cpp
    src/screen_mapper.cpp
    src/gesture_interpreter.cpp
    src/cursor_stabilizer.cpp
    src/settings.cpp
    src/os_controller.cpp
    src/calibration.cpp)
target_include_directories(os_integration PUBLIC
    "${CMAKE_CURRENT_SOURCE_DIR}/include"
    "${CMAKE_CURRENT_SOURCE_DIR}/../include")
target_compile_features(os_integration PUBLIC cxx_std_17)

set(osi_local_targets os_integration)

# ---------------------------------------------------------------- Win32 layer
if(WIN32)
    add_library(os_integration_win32 STATIC src/win32_input.cpp)
    target_link_libraries(os_integration_win32 PUBLIC os_integration user32)
    target_compile_definitions(os_integration_win32 PUBLIC
        WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE)
    list(APPEND osi_local_targets os_integration_win32)
endif()

# ---------------------------------------------------------------- tests
if(BUILD_TESTING)
    add_executable(os_integration_tests tests/test_os_integration.cpp)
    target_link_libraries(os_integration_tests PRIVATE os_integration)
    if(WIN32)
        target_link_libraries(os_integration_tests PRIVATE os_integration_win32)
        target_compile_definitions(os_integration_tests PRIVATE OSI_HAVE_WIN32=1)
    endif()
    add_test(NAME os_integration_tests COMMAND os_integration_tests)
    list(APPEND osi_local_targets os_integration_tests)
endif()

if(OSI_BUILD_BENCHMARKS)
    add_executable(os_integration_benchmark tests/benchmark_os_controller.cpp)
    target_link_libraries(os_integration_benchmark PRIVATE os_integration)
    list(APPEND osi_local_targets os_integration_benchmark)
endif()

# ---------------------------------------------------------------- applications
if(WIN32 AND OSI_BUILD_APPS)
    # Phase 1 deliverable: prove we can drive the Windows cursor.
    add_executable(os_demo tools/os_demo.cpp)
    target_link_libraries(os_demo PRIVATE os_integration_win32 winmm)
    list(APPEND osi_local_targets os_demo)

    # Tray app + calibration wizard. The library lets the core engine host
    # the tray in-process and feed it frames with TrayApp::submit_frame().
    add_library(os_integration_tray STATIC
        app/tray_app.cpp
        app/main_window.cpp
        app/settings_model.cpp
        app/calibration_wizard.cpp
        app/app_log.cpp)
    target_include_directories(os_integration_tray PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/app")
    target_link_libraries(os_integration_tray PUBLIC os_integration_win32 shell32 gdi32 ole32 dwmapi gdiplus)

    add_executable(handeye_tray WIN32 app/tray_main.cpp)
    target_link_libraries(handeye_tray PRIVATE os_integration_tray)
    list(APPEND osi_local_targets os_integration_tray)
    list(APPEND osi_local_targets handeye_tray)

    # Shown in the file properties of both launchers; build_package.ps1 passes the version of the installer.
    set(HANDEYE_VERSION "1.0.0" CACHE STRING "Version of the HandEye launchers (x.y.z)")
    string(REPLACE "." "," osi_version_numbers "${HANDEYE_VERSION},0")
    set(osi_version_definitions HANDEYE_VERSION_NUMBERS=${osi_version_numbers} HANDEYE_VERSION_TEXT="${HANDEYE_VERSION}")

    # Double-click launcher of the installed product (see packaging/README.md).
    add_executable(HandEye WIN32 packaging/launcher/handeye_launcher.cpp packaging/launcher/handeye.rc)
    target_compile_definitions(HandEye PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE ${osi_version_definitions})
    target_compile_features(HandEye PRIVATE cxx_std_17)
    target_link_libraries(HandEye PRIVATE shell32 gdi32 dwmapi comctl32 os_integration_win32 user32 bcrypt)
    list(APPEND osi_local_targets HandEye)

    if(BUILD_TESTING)
        # Tray tests run inside os_integration_tests, so the number of ctest entries is unchanged.
        target_sources(os_integration_tests PRIVATE tests/test_tray_app.cpp)
        target_link_libraries(os_integration_tests PRIVATE os_integration_tray)
        target_compile_definitions(os_integration_tests PRIVATE OSI_HAVE_TRAY=1)
    endif()

    if(OSI_BUILD_TESTER)
        # HandEye tester: a C interface around OsController (loaded by the
        # Python tester UI with ctypes) and a double-click launcher.
        add_library(os_integration_capi SHARED capi/osi_capi.cpp)
        target_include_directories(os_integration_capi PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/capi")
        target_compile_features(os_integration_capi PUBLIC cxx_std_17)
        target_link_libraries(os_integration_capi PRIVATE os_integration_win32)
        # Optional smoothing with Engineer 4's dsp_filter, used read-only. The
        # root build already defines the target; a standalone build adds it.
        if(NOT TARGET dsp_filter AND EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/../../dsp_filter/CMakeLists.txt")
            add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/../../dsp_filter"
                             "${CMAKE_CURRENT_BINARY_DIR}/dsp_filter")
        endif()
        if(TARGET dsp_filter)
            target_link_libraries(os_integration_capi PRIVATE dsp_filter)
            target_compile_definitions(os_integration_capi PRIVATE OSI_CAPI_WITH_DSP=1)
        endif()

        add_executable(HandEyeTester WIN32 tester/launcher/tester_launcher.cpp tester/launcher/tester.rc)
        target_compile_definitions(HandEyeTester PRIVATE WIN32_LEAN_AND_MEAN NOMINMAX UNICODE _UNICODE ${osi_version_definitions})
        target_compile_features(HandEyeTester PRIVATE cxx_std_17)
        target_link_libraries(HandEyeTester PRIVATE gdi32 dwmapi comctl32)
        add_dependencies(HandEyeTester os_integration_capi)
        list(APPEND osi_local_targets os_integration_capi HandEyeTester)

        if(BUILD_TESTING)
            add_executable(os_integration_capi_tests tests/test_capi.cpp)
            target_link_libraries(os_integration_capi_tests PRIVATE os_integration_capi)
            add_test(NAME os_integration_capi_tests COMMAND os_integration_capi_tests)
            list(APPEND osi_local_targets os_integration_capi_tests)
        endif()
    endif()
endif()

# Warnings apply to Engineer 5 targets only, never to teammates' targets.
foreach(osi_target IN LISTS osi_local_targets)
    set_target_properties(${osi_target} PROPERTIES CXX_EXTENSIONS OFF)
    if(MSVC)
        target_compile_options(${osi_target} PRIVATE /W4 /permissive- /utf-8)
    else()
        target_compile_options(${osi_target} PRIVATE -Wall -Wextra -Wpedantic)
    endif()
endforeach()
