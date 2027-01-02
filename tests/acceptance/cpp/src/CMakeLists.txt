# The code under test's own build, as a project using Replay has one: build.py
# configures it for one view of the recording REPLAY_RECORDING names, on
# Replay's CMake module, and has Replay's replay_build.py build that view's
# stages; or, with no recording, for production.

cmake_minimum_required(VERSION 3.21)
project(replay_proof CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(REPLAY_HOME "" CACHE PATH "Replay's C++ files")
set(REPLAY_RECORDING "" CACHE FILEPATH "The recording whose view this build is; none for production")
set(REPLAY_VIEW "" CACHE STRING "surface or implementation")

foreach(config "" _DEBUG _RELEASE _RELWITHDEBINFO _MINSIZEREL)
  set(CMAKE_RUNTIME_OUTPUT_DIRECTORY${config} ${CMAKE_SOURCE_DIR}/bin)
endforeach()

set(CODE fixed_array.cpp stack.cpp connection.cpp ticket.cpp pool.cpp client.cpp keeper.cpp meter.cpp gauge.cpp depot.cpp borrower.cpp
         kinds.cpp recorder.cpp geo.cpp plan.cpp chooser.cpp shop.cpp shelf.cpp maker.cpp worker.cpp ledger.cpp
         badge.cpp desk.cpp gate.cpp hall.cpp)
find_package(Threads REQUIRED)  # Worker's std::thread and std::async

# Production: the shipped program, with nothing from Replay.
add_executable(production production_main.cpp ${CODE})
target_include_directories(production PRIVATE ${REPLAY_HOME}/include)
target_link_libraries(production PRIVATE Threads::Threads)

if(REPLAY_RECORDING)
  include(${REPLAY_HOME}/cmake/Replay.cmake)
  # The code under test, with its headers, the recording's imports among them.
  add_library(code OBJECT ${CODE})
  target_include_directories(code PUBLIC ${CMAKE_SOURCE_DIR})
  target_link_libraries(code PUBLIC Replay::signal Threads::Threads)
  replay_add_recording(${REPLAY_RECORDING} VIEW ${REPLAY_VIEW} CODE code NAME ${REPLAY_VIEW})
endif()
