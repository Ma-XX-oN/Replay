# What Replay.cmake and Replay's calibration project (cpp/calibrate/CMakeLists.txt)
# share: Replay's own sources, and the settings of the programs Replay builds
# for a view. REPLAY_FRIDA_DEVKIT names frida-gum's devkit, and with MinGW
# REPLAY_FRIDA_SHIM the folder of the DLL of its C functions, for the
# implementation view.

include_guard(GLOBAL)

get_filename_component(REPLAY_HOME "${CMAKE_CURRENT_LIST_DIR}/.." ABSOLUTE)  # Replay for C++
set(REPLAY_INCLUDES ${REPLAY_HOME}/include ${REPLAY_HOME}/include/replay ${REPLAY_HOME}/src)
set(REPLAY_RUNNER ${REPLAY_HOME}/src/runner.cpp)
set(REPLAY_ENGINE_SOURCES)
foreach(part engine state names failures matching playback symbols replay_jump)
  list(APPEND REPLAY_ENGINE_SOURCES ${REPLAY_HOME}/src/${part}.cpp)
endforeach()
set(REPLAY_INTERCEPT_SOURCES ${REPLAY_HOME}/src/intercept.cpp)

# Replay's flags for a view (REPLAY.md "Playback"): optimisation and inlining
# off, so every call can be hooked and matched, and with GCC the ABI's stack
# alignment kept at every call, which the hook replacing a function needs.
# REPLAY_PROOF_KEEP_IPA_STACK_ALIGNMENT, a switch of Replay's own tests, leaves
# GCC's alignment reduced, for the case of hooks that realign their stack.
function(replay_no_opt out)
  if(MSVC)
    set(flags /Od /Ob0)
  else()
    set(flags -O0 -fno-inline)
    if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU" AND NOT "$ENV{REPLAY_PROOF_KEEP_IPA_STACK_ALIGNMENT}")
      list(APPEND flags -fno-ipa-stack-alignment)
    endif()
  endif()
  set(${out} ${flags} PARENT_SCOPE)
endfunction()

# Compiled as one of Replay's programs for `view`: Replay's headers, the static
# C runtime frida-gum.lib is built against, threads, and in the implementation
# view interception, with frida-gum's headers.
function(replay_program target view)
  target_include_directories(${target} PRIVATE ${REPLAY_INCLUDES})
  set_property(TARGET ${target} PROPERTY MSVC_RUNTIME_LIBRARY MultiThreaded)
  find_package(Threads REQUIRED)
  target_link_libraries(${target} PRIVATE Threads::Threads)
  if(view STREQUAL "implementation")
    target_compile_definitions(${target} PRIVATE REPLAY_INTERCEPT=1)
    target_include_directories(${target} PRIVATE ${REPLAY_FRIDA_DEVKIT})
  endif()
endfunction()

# Linked with frida-gum: its library, or with MinGW, which can't link the
# devkit's MSVC-built library, the DLL of its C functions, copied beside the
# program.
function(replay_link_frida target)
  if(MSVC)
    target_link_libraries(${target} PRIVATE ${REPLAY_FRIDA_DEVKIT}/frida-gum.lib)
  elseif(WIN32)
    target_link_libraries(${target} PRIVATE ${REPLAY_FRIDA_SHIM}/fridashim.lib)
    add_custom_command(TARGET ${target} POST_BUILD
                       COMMAND ${CMAKE_COMMAND} -E copy_if_different ${REPLAY_FRIDA_SHIM}/fridashim.dll
                               $<TARGET_FILE_DIR:${target}>)
  elseif(APPLE)
    target_link_libraries(${target} PRIVATE ${REPLAY_FRIDA_DEVKIT}/libfrida-gum.a resolv m dl)
  else()
    target_link_libraries(${target} PRIVATE ${REPLAY_FRIDA_DEVKIT}/libfrida-gum.a m resolv atomic dl rt pthread)
  endif()
endfunction()

# Linked as a runner for `view`: with what names the executable's functions in
# failure reports, MSVC's PDB, MinGW's COFF symbol table or dladdr(), and in
# the implementation view with frida-gum.
function(replay_runner_links target view)
  if(MSVC)
    target_compile_options(${target} PRIVATE /Zi)
    target_link_options(${target} PRIVATE /DEBUG /INCREMENTAL:NO /OPT:NOREF /OPT:NOICF)
    target_link_libraries(${target} PRIVATE dbghelp)
  elseif(WIN32)  # MinGW: symbols.cpp names functions from the executable's COFF symbol table
    target_link_libraries(${target} PRIVATE dbghelp)
  elseif(NOT APPLE)
    target_link_options(${target} PRIVATE -rdynamic)  # dladdr() names the executable's functions
    target_link_libraries(${target} PRIVATE dl)
  endif()
  if(view STREQUAL "implementation")
    replay_link_frida(${target})
  endif()
endfunction()
