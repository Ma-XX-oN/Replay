# Replay's acceptance suite, the cases of the proof of its design, as one
# build: every case's result is a file the build makes, so the build tool runs
# the cases in parallel and does what they share once. For C++, on Replay's
# CMake module (cpp/cmake/Replay.cmake): each code state's code is compiled
# once, Replay's engine and the toolchain's calibration once per view; each
# case compiles only its runner, with the header generated from its
# recording, links, and runs. A case run through its
# recording's own commands instead: every Python case, and the C++ cases whose
# build is what they test. The `check` target then judges every case
# (harness/judge.py), from the cases in harness/cases-<lang>.jsonl.
#
#   cmake -S tests/acceptance -B <dir> -G Ninja [-DREPLAY_LANGS=cpp|python]
#   cmake --build <dir> --target check

cmake_minimum_required(VERSION 3.21)  # file(COPY_FILE)
project(replay_proof_cases LANGUAGES NONE)

# The configuration the cases built through their own commands use (build.py),
# unless another is given: calibration keeps its facts by the flags, so the
# graph's and theirs are the same, measured once.
if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE RelWithDebInfo CACHE STRING "The configuration the cases are built in" FORCE)
endif()

set(REPLAY_LANGS "cpp;python" CACHE STRING "The languages whose cases are built and run")
find_package(Python3 REQUIRED COMPONENTS Interpreter)

set(PROOF ${CMAKE_CURRENT_SOURCE_DIR})
get_filename_component(REPO "${PROOF}/../.." ABSOLUTE)
set(REPLAY_HOME ${REPO}/cpp)     # Replay for C++
set(PYTHON_HOME ${REPO}/python)  # Replay for Python, the folder its package is in
set(HARNESS ${PROOF}/harness)
set(OUT ${CMAKE_BINARY_DIR}/outputs)
set(RUNS ${CMAKE_BINARY_DIR}/runs)
set(WORK ${CMAKE_BINARY_DIR}/work)
file(MAKE_DIRECTORY ${OUT})
set(CONTROLLER ${HARNESS}/controller.cmake)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${HARNESS}/cases.py ${HARNESS}/list_cases.py)

# The project whose .replay/ keeps calibration's facts and frida-gum's devkit,
# found once from this build's source directory and handed to every node, so
# the builds in working copies outside it share them.
execute_process(COMMAND ${Python3_EXECUTABLE} ${REPLAY_HOME}/tools/replay_project.py dir ${CMAKE_SOURCE_DIR}
                OUTPUT_VARIABLE REPLAY_PROJECT_DIR OUTPUT_STRIP_TRAILING_WHITESPACE RESULT_VARIABLE rc)
if(NOT rc EQUAL 0)
  message(FATAL_ERROR "replay_project.py could not find the project")
endif()
file(TO_CMAKE_PATH "${REPLAY_PROJECT_DIR}" REPLAY_PROJECT_DIR)

# The toolchain's tags, which choose a case's overrides (harness/cases.py).
if(CMAKE_HOST_WIN32)
  set(TAGS windows)
elseif(CMAKE_HOST_APPLE)
  set(TAGS macos)
else()
  set(TAGS linux)
endif()
if(CMAKE_HOST_SYSTEM_PROCESSOR MATCHES "^(arm64|ARM64|aarch64)$")
  list(APPEND TAGS arm64)
else()
  list(APPEND TAGS x64)
endif()

if("cpp" IN_LIST REPLAY_LANGS)
  enable_language(CXX)
  enable_testing()  # the CTest tests Replay's module adds, which the ctest cases run
  include(${HARNESS}/cpp.cmake)
endif()

function(replay_case lang id state recording view how checks envfile)
  set(src ${PROOF}/${lang}/src)
  set(rec ${src}/recordings/${recording}.jsonl)
  if(how STREQUAL "graph")
    replay_cpp_case(${id} ${state} ${rec} ${view} ${checks})
    return()
  endif()
  file(GLOB_RECURSE stage_files ${PROOF}/${lang}/stages/${state}/*)
  set(depends ${CONTROLLER} ${rec} ${LANG_FILES_${lang}} ${stage_files})
  if(NOT envfile STREQUAL "none")
    list(APPEND depends ${envfile})
  endif()
  if(lang STREQUAL "cpp")
    # The view's calibration, which Replay's module makes once, before it: the
    # case's own build then finds the facts kept.
    list(APPEND depends replay_calibration_${view})
  endif()
  add_custom_command(OUTPUT ${OUT}/${id}.done
                     COMMAND ${CMAKE_COMMAND} -DMODE=protocol -DLANG=${lang} -DSRC=${src}
                             -DSTAGES=${PROOF}/${lang}/stages -DSTATE=${state} -DRECORDING=${recording} -DVIEW=${view}
                             -DWORK=${WORK}/${id} -DOUT=${OUT}/${id} -DCHECKS=${checks} -DENVFILE=${envfile}
                             -DREPLAY_HOME=${REPLAY_HOME} -DPYTHON_HOME=${PYTHON_HOME}
                             -DREPLAY_PROJECT_DIR=${REPLAY_PROJECT_DIR} -P ${CONTROLLER}
                     DEPENDS ${depends}
                     COMMENT "Case ${id} (${lang}), through its recording's commands")
  set_property(GLOBAL APPEND PROPERTY REPLAY_OUTPUTS ${OUT}/${id}.done)
endfunction()

# A case of the CTest test Replay's module added for case `of`, run with ctest
# once its runner is built. One at a time, since ctest keeps one log per build.
function(replay_ctest lang id of)
  get_property(previous GLOBAL PROPERTY REPLAY_LAST_CTEST)
  add_custom_command(OUTPUT ${OUT}/${id}.done
                     COMMAND ${CMAKE_COMMAND} -DMODE=ctest -DTEST=${of} -DBUILD=${CMAKE_BINARY_DIR}
                             -DCTEST=${CMAKE_CTEST_COMMAND} -DOUT=${OUT}/${id} -P ${CONTROLLER}
                     DEPENDS ${of} ${CONTROLLER} ${previous}
                     COMMENT "Case ${id} (${lang}), case ${of}'s CTest test")
  set_property(GLOBAL PROPERTY REPLAY_LAST_CTEST ${OUT}/${id}.done)
  set_property(GLOBAL APPEND PROPERTY REPLAY_OUTPUTS ${OUT}/${id}.done)
endfunction()

function(replay_production lang id)
  add_custom_command(OUTPUT ${OUT}/${id}.done
                     COMMAND ${CMAKE_COMMAND} -DMODE=production -DLANG=${lang} -DSRC=${PROOF}/${lang}/src
                             -DWORK=${WORK}/${id} -DOUT=${OUT}/${id} -DPYTHON=${Python3_EXECUTABLE}
                             -DREPLAY_HOME=${REPLAY_HOME} -DREPLAY_PROJECT_DIR=${REPLAY_PROJECT_DIR} -P ${CONTROLLER}
                     DEPENDS ${CONTROLLER} ${LANG_FILES_${lang}}
                     COMMENT "Case ${id} (${lang}), the production check")
  set_property(GLOBAL APPEND PROPERTY REPLAY_OUTPUTS ${OUT}/${id}.done)
endfunction()

string(REPLACE ";" " " tags "${TAGS}")
set(LANG_HOME_cpp ${REPLAY_HOME})
set(LANG_HOME_python ${PYTHON_HOME}/replay)
foreach(lang ${REPLAY_LANGS})
  file(GLOB_RECURSE LANG_FILES_${lang} ${PROOF}/${lang}/src/* ${LANG_HOME_${lang}}/*)
  list(FILTER LANG_FILES_${lang} EXCLUDE REGEX "/__pycache__/")  # what running Python leaves, not sources
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${HARNESS}/cases-${lang}.jsonl)
  execute_process(COMMAND ${Python3_EXECUTABLE} ${HARNESS}/list_cases.py ${lang} "${tags}"
                          ${CMAKE_BINARY_DIR}/cases-${lang}.cmake ${CMAKE_BINARY_DIR}/env
                  RESULT_VARIABLE rc)
  if(NOT rc EQUAL 0)
    message(FATAL_ERROR "harness/list_cases.py ${lang} failed")
  endif()
  include(${CMAKE_BINARY_DIR}/cases-${lang}.cmake)
endforeach()

get_property(outputs GLOBAL PROPERTY REPLAY_OUTPUTS)
add_custom_target(check
                  COMMAND ${CMAKE_COMMAND} -E env REPLAY_PROJECT_DIR=${REPLAY_PROJECT_DIR}
                          ${Python3_EXECUTABLE} ${HARNESS}/judge.py "${tags}" ${OUT} ${RUNS} ${WORK} ${REPLAY_LANGS}
                  DEPENDS ${outputs} ${HARNESS}/judge.py
                  COMMENT "Judging every case"
                  USES_TERMINAL)
