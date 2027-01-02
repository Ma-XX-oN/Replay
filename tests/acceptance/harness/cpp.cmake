# The C++ part of the case graph (tests/acceptance/CMakeLists.txt), on
# Replay's CMake module: each code state's code, compiled once, and
# replay_cpp_case(), which adds one case through replay_add_recording, with
# the node that runs it for harness/judge.py. The module builds Replay's engine
# and each view's calibration once.

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
include(${REPLAY_HOME}/cmake/Replay.cmake)  # Replay for C++ (REPLAY_HOME, set by the CMakeLists.txt that includes this)

set(CPP_SRC ${PROOF}/cpp/src)
set(CPP_STAGES ${PROOF}/cpp/stages)

if(MSVC)
  list(APPEND TAGS msvc)
elseif(WIN32)
  list(APPEND TAGS mingw)
endif()
if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  list(APPEND TAGS gcc)
elseif(CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  list(APPEND TAGS clang)
endif()

set(CODE fixed_array.cpp stack.cpp connection.cpp ticket.cpp pool.cpp client.cpp keeper.cpp meter.cpp gauge.cpp depot.cpp borrower.cpp
         kinds.cpp recorder.cpp geo.cpp plan.cpp chooser.cpp shop.cpp shelf.cpp maker.cpp worker.cpp ledger.cpp
         badge.cpp desk.cpp gate.cpp hall.cpp)
find_package(Threads REQUIRED)  # Worker's std::thread and std::async

# Each code state's code, compiled once: src/ with stages/<state>/ laid over
# it, copied now (CMake configures again when either changes). Replay adds its
# flags when a case first names it as CODE.
file(GLOB_RECURSE copied ${CPP_SRC}/* ${CPP_STAGES}/*)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${copied})
function(state_code state)
  if(TARGET code_${state})
    return()
  endif()
  set(dir ${CMAKE_BINARY_DIR}/states/${state})
  file(REMOVE_RECURSE ${dir})
  file(COPY ${CPP_SRC}/ DESTINATION ${dir})
  if(NOT state STREQUAL "written")
    # file(COPY) skips a file whose copy has the same timestamp, as a checkout
    # gives src/ and stages/ alike, so each file laid over is copied by name.
    file(GLOB_RECURSE over RELATIVE ${CPP_STAGES}/${state} ${CPP_STAGES}/${state}/*)
    foreach(f ${over})
      file(COPY_FILE ${CPP_STAGES}/${state}/${f} ${dir}/${f})
    endforeach()
  endif()
  list(TRANSFORM CODE PREPEND ${dir}/ OUTPUT_VARIABLE files)
  add_library(code_${state} OBJECT ${files})
  # Its headers, the recording's imports among them, and Replay's signal.
  target_include_directories(code_${state} PUBLIC ${dir})
  target_link_libraries(code_${state} PUBLIC Replay::signal Threads::Threads)
endfunction()

# One case the graph builds: its runner, through replay_add_recording against
# the state's code, and the node that runs it.
function(replay_cpp_case id state rec view checks)
  state_code(${state})
  replay_add_recording(${rec} VIEW ${view} CODE code_${state} NAME ${id})
  set_target_properties(${id} PROPERTIES RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin/${id})
  add_custom_command(OUTPUT ${OUT}/${id}.done
                     COMMAND ${CMAKE_COMMAND} -DMODE=exe -DLANG=cpp -DEXE=$<TARGET_FILE:${id}> -DRECORDING=${rec}
                             -DOUT=${OUT}/${id} -DRUNDIR=${RUNS}/${id} -DCHECKS=${checks}
                             -DREPLAY_HOME=${REPLAY_HOME} -DREPLAY_PROJECT_DIR=${REPLAY_PROJECT_DIR}
                             -P ${CONTROLLER}
                     DEPENDS ${id} ${CONTROLLER}
                     COMMENT "Running case ${id}")
  set_property(GLOBAL APPEND PROPERTY REPLAY_OUTPUTS ${OUT}/${id}.done)
endfunction()
