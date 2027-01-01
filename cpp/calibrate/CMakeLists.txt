# Replay's calibration program and self-check (REPLAY.md "C++ objects and
# constructors", Calibration), built with a view's own toolchain. Replay.cmake
# has calibrate.py build them through replay_nested.py, which configures this
# project, in the view's build, only when calibrate.py has no facts or
# self-check kept for the toolchain.
#
#   calibrate_<view>          the probes, run one group per process
#   selfcheck_implementation  the implementation view's runner on Replay's own
#                             probe classes, with the facts just measured

cmake_minimum_required(VERSION 3.21)
project(replay_calibration CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(REPLAY_VIEW "" CACHE STRING "The view calibrated: surface or implementation")
set(REPLAY_OPTIONS "" CACHE STRING "The compile options of the view's engine, Replay's flags among them")
set(REPLAY_GENERATED_DIR "" CACHE PATH "Where calibrate.py writes the calibration header and the self-check's map")
set(REPLAY_FRIDA_DEVKIT "" CACHE PATH "frida-gum's devkit, for the implementation view")
set(REPLAY_FRIDA_SHIM "" CACHE PATH "MinGW: the folder of the DLL of frida-gum's C functions")
include(${CMAKE_CURRENT_SOURCE_DIR}/../cmake/replay_common.cmake)

# calibrate.py runs the programs from bin/, whatever the configuration.
foreach(config "" _DEBUG _RELEASE _RELWITHDEBINFO _MINSIZEREL)
  set(CMAKE_RUNTIME_OUTPUT_DIRECTORY${config} ${CMAKE_BINARY_DIR}/bin)
endforeach()

set(calibrate calibrate_${REPLAY_VIEW})
add_executable(${calibrate} calibrate.cpp ${REPLAY_HOME}/src/replay_jump.cpp)
replay_program(${calibrate} ${REPLAY_VIEW})
target_compile_options(${calibrate} PRIVATE ${REPLAY_OPTIONS})
if(MSVC)
  target_compile_options(${calibrate} PRIVATE /bigobj)
  target_link_options(${calibrate} PRIVATE /INCREMENTAL:NO /OPT:NOREF /OPT:NOICF)
elseif(WIN32)
  target_compile_options(${calibrate} PRIVATE -Wa,-mbig-obj)
endif()

if(REPLAY_VIEW STREQUAL "implementation")
  replay_link_frida(${calibrate})

  add_executable(selfcheck_implementation ${REPLAY_RUNNER} ${REPLAY_ENGINE_SOURCES} ${REPLAY_INTERCEPT_SOURCES}
                 selfcheck/selfcheck.cpp)
  replay_program(selfcheck_implementation implementation)
  target_compile_options(selfcheck_implementation PRIVATE ${REPLAY_OPTIONS})
  # Its recording's import is selfcheck/selfcheck.h; its map and the facts are in REPLAY_GENERATED_DIR.
  target_include_directories(selfcheck_implementation PRIVATE ${CMAKE_CURRENT_SOURCE_DIR} ${REPLAY_GENERATED_DIR})
  target_compile_definitions(selfcheck_implementation PRIVATE "REPLAY_GENERATED=\"selfcheck_generated.h\""
                                                              "REPLAY_CALIBRATION=\"replay_calibration_implementation.h\"")
  replay_runner_links(selfcheck_implementation implementation)
endif()
