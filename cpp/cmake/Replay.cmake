# Replay for C++ in a project's CMake build (REPLAY.md).
#
#   include(<replay>/cpp/cmake/Replay.cmake)
#   enable_testing()
#   replay_add_recording(<recording> VIEW surface|implementation CODE <target>... [NAME <name>])
#
# replay_add_recording adds a recording's runner, built against the project's
# own code targets, and a CTest test that runs it, named <name>
# (replay_<recording>_<view> by default). The code under test is compiled
# once, with Replay's flags added to its targets: optimisation and inlining
# off, which both views need, so the project configures a test build
# directory of its own for them. A code target is a static, object or
# interface library: the implementation view links the code under test into
# the runner, never as a shared library (REPLAY.md "C++ objects and
# constructors"). Replay's engine and each view's calibration are built once
# per build, whatever the number of recordings.
#
# A recording run through its own commands (REPLAY.md "Build and run
# protocol") names, as its view's `build`,
#   ["python", "<replay>/cpp/tools/replay_build.py", "<build-dir>", "<name>"]
# (with "--config", "<config>" for a multi-config generator), which builds its
# stages in order and reports why one failed, and as its `run` the runner's
# executable. The project is the top of the Git work tree holding the build's
# source directory, or REPLAY_PROJECT_DIR: calibration's facts and frida-gum's
# devkit are kept in its .replay/ (cpp/tools/replay_project.py).
#
# Replay::signal carries the include path of <Replay.hpp>, the
# not-implemented signal a skeleton calls, for the project's code in any build.
#
# Each view's calibration runs calibrate.py, which uses the facts kept for the
# view's toolchain or measures them, building Replay's calibration project
# (cpp/calibrate/CMakeLists.txt) with the same generator, compiler and flags
# through replay_nested.py only then.

include_guard(GLOBAL)
if(CMAKE_VERSION VERSION_LESS 3.21)
  message(FATAL_ERROR "Replay needs CMake 3.21 or later; this is ${CMAKE_VERSION}")
endif()
include(${CMAKE_CURRENT_LIST_DIR}/replay_common.cmake)

if(NOT TARGET replay_signal)
  add_library(replay_signal INTERFACE)
  target_include_directories(replay_signal INTERFACE ${REPLAY_HOME}/include)
  add_library(Replay::signal ALIAS replay_signal)
endif()

set(REPLAY_BINARY_DIR ${CMAKE_BINARY_DIR}/replay)
# A configuration's own folder, for the files a view's calibration depends on.
set(_REPLAY_CONFIG_DIR "$<IF:$<BOOL:$<CONFIG>>,$<CONFIG>,default>")

# `value` as a JSON string.
function(_replay_json out value)
  string(REPLACE "\\" "\\\\" value "${value}")
  string(REPLACE "\"" "\\\"" value "${value}")
  set(${out} "\"${value}\"" PARENT_SCOPE)
endfunction()

# The flags of variable `prefix` (CMAKE_CXX_FLAGS, CMAKE_EXE_LINKER_FLAGS) for
# the configuration being built, as a generator expression.
function(_replay_config_flags out prefix)
  set(configs ${CMAKE_CONFIGURATION_TYPES})
  if(NOT configs AND CMAKE_BUILD_TYPE)
    set(configs ${CMAKE_BUILD_TYPE})
  endif()
  set(flags "")
  foreach(config ${configs})
    string(TOUPPER "${config}" upper)
    string(APPEND flags "$<$<CONFIG:${config}>:${${prefix}_${upper}}>")
  endforeach()
  set(${out} "${flags}" PARENT_SCOPE)
endfunction()

# Once per build: Python, the project, and the files calibration depends on.
function(_replay_init)
  get_property(done GLOBAL PROPERTY _REPLAY_INIT)
  if(done)
    return()
  endif()
  set_property(GLOBAL PROPERTY _REPLAY_INIT TRUE)
  if(NOT Python3_EXECUTABLE)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
  endif()
  set(_REPLAY_PYTHON ${Python3_EXECUTABLE} CACHE INTERNAL "The Python Replay's tools run on")
  execute_process(COMMAND ${Python3_EXECUTABLE} ${REPLAY_HOME}/tools/replay_project.py dir ${CMAKE_SOURCE_DIR}
                  OUTPUT_VARIABLE project OUTPUT_STRIP_TRAILING_WHITESPACE RESULT_VARIABLE rc)
  if(NOT rc EQUAL 0)
    message(FATAL_ERROR "Replay: replay_project.py could not find the project")
  endif()
  file(TO_CMAKE_PATH "${project}" project)
  set(_REPLAY_PROJECT ${project} CACHE INTERNAL "The project whose .replay/ Replay keeps its facts and devkit in")
  file(GLOB_RECURSE sources ${REPLAY_HOME}/include/* ${REPLAY_HOME}/src/* ${REPLAY_HOME}/calibrate/*
       ${REPLAY_HOME}/tools/* ${REPLAY_HOME}/cmake/*)
  list(FILTER sources EXCLUDE REGEX "/__pycache__/")
  set(_REPLAY_SOURCES ${sources} CACHE INTERNAL "Replay's sources, which a view's calibration depends on")
endfunction()

# Once per build, for the implementation view: frida-gum's devkit, FRIDA_DEVKIT
# or the pinned version downloaded into the project's .replay/devkit/, and with
# MinGW the DLL of its C functions.
function(_replay_devkit)
  get_property(done GLOBAL PROPERTY _REPLAY_DEVKIT)
  if(done)
    return()
  endif()
  set_property(GLOBAL PROPERTY _REPLAY_DEVKIT TRUE)
  set(shim)
  if(WIN32 AND NOT MSVC)
    set(shim --shim)
  endif()
  execute_process(COMMAND ${_REPLAY_PYTHON} ${REPLAY_HOME}/tools/replay_project.py devkit ${_REPLAY_PROJECT} ${shim}
                  OUTPUT_VARIABLE kits ERROR_VARIABLE err OUTPUT_STRIP_TRAILING_WHITESPACE RESULT_VARIABLE rc)
  if(NOT rc EQUAL 0)
    message(FATAL_ERROR "Replay: frida-gum's devkit: ${kits}${err}")
  endif()
  string(REPLACE "\n" ";" kits "${kits}")
  list(GET kits 0 kit)
  file(TO_CMAKE_PATH "${kit}" kit)
  set(REPLAY_FRIDA_DEVKIT ${kit} CACHE INTERNAL "frida-gum's devkit")
  if(shim)
    list(GET kits 1 dll)
    file(TO_CMAKE_PATH "${dll}" dll)
    set(REPLAY_FRIDA_SHIM ${dll} CACHE INTERNAL "MinGW: the folder of the DLL of frida-gum's C functions")
  endif()
  execute_process(COMMAND ${_REPLAY_PYTHON} ${REPLAY_HOME}/tools/replay_project.py version
                  OUTPUT_VARIABLE version OUTPUT_STRIP_TRAILING_WHITESPACE)
  set(REPLAY_FRIDA_VERSION ${version} CACHE STRING
      "frida-gum's version, in calibration's key: Replay's pinned one, unless FRIDA_DEVKIT names another")
endfunction()

# Once per view: its calibration, and Replay's engine compiled with it.
function(_replay_view view)
  get_property(done GLOBAL PROPERTY _REPLAY_VIEW_${view})
  if(done)
    return()
  endif()
  set_property(GLOBAL PROPERTY _REPLAY_VIEW_${view} TRUE)
  set(dir ${REPLAY_BINARY_DIR}/calibration/${view}/${_REPLAY_CONFIG_DIR})
  set(header replay_calibration_${view}.h)

  set(engine replay_engine_${view})
  if(view STREQUAL "implementation")
    add_library(${engine} OBJECT ${REPLAY_ENGINE_SOURCES} ${REPLAY_INTERCEPT_SOURCES})
  else()
    add_library(${engine} OBJECT ${REPLAY_ENGINE_SOURCES})
  endif()
  replay_program(${engine} ${view})
  replay_no_opt(no_opt)
  target_compile_options(${engine} PRIVATE ${no_opt})
  # The options the view compiles with, the project's own and Replay's flags:
  # the calibration program is compiled with them too, and they're in its key.
  get_target_property(options ${engine} COMPILE_OPTIONS)
  if(MSVC)
    target_compile_options(${engine} PRIVATE /Zi)
  endif()
  target_include_directories(${engine} PRIVATE ${dir})
  target_compile_definitions(${engine} PRIVATE "REPLAY_CALIBRATION=\"${header}\"")

  # The view's toolchain, which calibration's facts are kept by, and how its
  # calibration project is configured, per configuration.
  _replay_config_flags(config_cxx CMAKE_CXX_FLAGS)
  _replay_config_flags(config_link CMAKE_EXE_LINKER_FLAGS)
  string(JOIN " " spaced ${options})
  get_filename_component(executable ${CMAKE_CXX_COMPILER} NAME)
  set(frida "")
  if(view STREQUAL "implementation")
    set(frida ${REPLAY_FRIDA_VERSION})
  endif()
  file(GENERATE OUTPUT ${dir}/toolchain.txt CONTENT
       "compiler=${CMAKE_CXX_COMPILER_ID}\nversion=${CMAKE_CXX_COMPILER_VERSION}\nexecutable=${executable}
target=${CMAKE_SYSTEM_NAME}-${CMAKE_SYSTEM_PROCESSOR}\narch=${CMAKE_CXX_COMPILER_ARCHITECTURE_ID}
processor=${CMAKE_SYSTEM_PROCESSOR}\nflags=${CMAKE_CXX_FLAGS} ${config_cxx} ${spaced}\nfrida=${frida}\n"
       TARGET ${engine})
  set(json "{")
  foreach(pair "source=${REPLAY_HOME}/calibrate" "build=${dir}/build" "generator=${CMAKE_GENERATOR}"
               "platform=${CMAKE_GENERATOR_PLATFORM}" "toolset=${CMAKE_GENERATOR_TOOLSET}"
               "make_program=${CMAKE_MAKE_PROGRAM}" "compiler=${CMAKE_CXX_COMPILER}" "config=$<CONFIG>"
               "cxx_flags=${CMAKE_CXX_FLAGS}" "config_cxx_flags=${config_cxx}"
               "linker_flags=${CMAKE_EXE_LINKER_FLAGS}" "config_linker_flags=${config_link}" "view=${view}"
               "generated=${dir}" "frida_devkit=${REPLAY_FRIDA_DEVKIT}" "frida_shim=${REPLAY_FRIDA_SHIM}")
    string(FIND "${pair}" "=" eq)
    string(SUBSTRING "${pair}" 0 ${eq} key)
    math(EXPR from "${eq} + 1")
    string(SUBSTRING "${pair}" ${from} -1 value)
    _replay_json(value "${value}")
    string(APPEND json "\"${key}\": ${value}, ")
  endforeach()
  _replay_json(joined "${options}")  # the list as CMake keeps it, joined by ;
  string(APPEND json "\"options\": ${joined}}\n")
  file(GENERATE OUTPUT ${dir}/nested.json CONTENT "${json}" TARGET ${engine})

  add_custom_command(OUTPUT ${dir}/${header}
                     COMMAND ${CMAKE_COMMAND} -E env REPLAY_PROJECT_DIR=${_REPLAY_PROJECT}
                             ${_REPLAY_PYTHON} ${REPLAY_HOME}/calibrate/calibrate.py ${view} ${dir}/toolchain.txt
                             ${dir}/build/bin ${dir} -- ${_REPLAY_PYTHON} ${REPLAY_HOME}/tools/replay_nested.py
                             ${dir}/nested.json
                     DEPENDS ${dir}/toolchain.txt ${dir}/nested.json ${_REPLAY_SOURCES}
                     COMMENT "Calibrating Replay's ${view} view"
                     VERBATIM)
  add_custom_target(replay_calibration_${view} DEPENDS ${dir}/${header})
  add_dependencies(${engine} replay_calibration_${view})
endfunction()

# Once per code target: Replay's flags added, and the static C runtime frida-gum
# is built against; a shared library refused.
function(_replay_code target)
  if(NOT TARGET ${target})
    message(FATAL_ERROR "Replay: CODE ${target} is not a target")
  endif()
  get_property(done TARGET ${target} PROPERTY _REPLAY_CODE)
  if(done)
    return()
  endif()
  set_property(TARGET ${target} PROPERTY _REPLAY_CODE TRUE)
  get_target_property(type ${target} TYPE)
  if(type STREQUAL "INTERFACE_LIBRARY")
    return()  # compiled in the runner, with its flags
  endif()
  if(NOT type MATCHES "^(STATIC_LIBRARY|OBJECT_LIBRARY)$")
    message(FATAL_ERROR "Replay: CODE ${target} is a ${type}: the code under test must be a static, object or "
                        "interface library, linked into the runner (REPLAY.md \"C++ objects and constructors\")")
  endif()
  replay_no_opt(no_opt)
  target_compile_options(${target} PRIVATE ${no_opt})
  set_property(TARGET ${target} PROPERTY MSVC_RUNTIME_LIBRARY MultiThreaded)
endfunction()

# replay_add_recording(<recording> VIEW surface|implementation CODE <target>... [NAME <name>])
function(replay_add_recording recording)
  cmake_parse_arguments(PARSE_ARGV 1 arg "" "VIEW;NAME" "CODE")
  if(NOT arg_VIEW MATCHES "^(surface|implementation)$")
    message(FATAL_ERROR "Replay: replay_add_recording(${recording}) needs VIEW surface or VIEW implementation")
  endif()
  if(NOT arg_CODE)
    message(FATAL_ERROR "Replay: replay_add_recording(${recording}) needs the CODE under test")
  endif()
  set(view ${arg_VIEW})
  get_filename_component(recording ${recording} ABSOLUTE)
  if(arg_NAME)
    set(name ${arg_NAME})
  else()
    get_filename_component(stem ${recording} NAME_WE)
    string(MAKE_C_IDENTIFIER "replay_${stem}_${view}" name)
  endif()

  _replay_init()
  if(view STREQUAL "implementation")
    _replay_devkit()
  endif()
  _replay_view(${view})
  set(buildable)
  foreach(code ${arg_CODE})
    _replay_code(${code})
    get_target_property(type ${code} TYPE)
    if(NOT type STREQUAL "INTERFACE_LIBRARY")
      list(APPEND buildable ${code})
    endif()
  endforeach()

  # The map generated from the recording.
  set(gen ${REPLAY_BINARY_DIR}/gen/${name})
  file(GLOB generator ${REPLAY_HOME}/tools/replay_gen/replay_gen.py ${REPLAY_HOME}/tools/replay_gen/cppgen/*.py)
  add_custom_command(OUTPUT ${gen}/replay_generated_${view}.h
                     COMMAND ${_REPLAY_PYTHON} ${REPLAY_HOME}/tools/replay_gen/replay_gen.py ${recording} ${view}
                             ${gen}/replay_generated_${view}.h
                     DEPENDS ${recording} ${generator}
                     COMMENT "Generating ${name}'s map from its recording"
                     VERBATIM)
  add_custom_target(${name}_map DEPENDS ${gen}/replay_generated_${view}.h)

  # The recording's configuration record: its imports, each compiled on its own
  # (REPLAY.md "Build and run protocol"), the view's cwd, and whether it has
  # check calls. A malformed one has none of them; the map reports it.
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${recording})
  file(READ ${recording} text)
  string(FIND "${text}" "\n" eol)
  string(SUBSTRING "${text}" 0 ${eol} config)
  string(JSON count ERROR_VARIABLE none LENGTH "${config}" imports)
  set(imports)
  if(none OR count EQUAL 0)
    set(count 0)
    set(lines "// no imports")
  else()
    set(lines)
    math(EXPR last "${count} - 1")
    foreach(k RANGE ${last})
      string(JSON line GET "${config}" imports ${k})
      list(APPEND lines "${line}")
    endforeach()
  endif()
  set(k 0)
  foreach(line IN LISTS lines)
    file(WRITE ${gen}/import_check_${k}.cpp.in "${line}\n")
    configure_file(${gen}/import_check_${k}.cpp.in ${gen}/import_check_${k}.cpp COPYONLY)
    list(APPEND imports ${gen}/import_check_${k}.cpp)
    math(EXPR k "${k} + 1")
  endforeach()
  add_library(${name}_imports OBJECT ${imports})
  target_link_libraries(${name}_imports PRIVATE ${arg_CODE} replay_signal)
  string(JSON cwd ERROR_VARIABLE none GET "${config}" ${view} cwd)
  if(none)
    set(cwd "")
  endif()
  string(FIND "${text}" "\"check\"" at)

  # The runner: Replay's fixed one, with the map, the view's engine and the code.
  add_executable(${name} ${REPLAY_RUNNER} $<TARGET_OBJECTS:replay_engine_${view}>)
  target_link_libraries(${name} PRIVATE ${arg_CODE})
  replay_program(${name} ${view})
  replay_no_opt(no_opt)
  target_compile_options(${name} PRIVATE ${no_opt})
  target_include_directories(${name} PRIVATE ${gen} ${REPLAY_BINARY_DIR}/calibration/${view}/${_REPLAY_CONFIG_DIR})
  target_compile_definitions(${name} PRIVATE "REPLAY_GENERATED=\"replay_generated_${view}.h\""
                                             "REPLAY_CALIBRATION=\"replay_calibration_${view}.h\"")
  replay_runner_links(${name} ${view})
  add_dependencies(${name} ${name}_map ${name}_imports replay_calibration_${view})

  set(checks)
  if(at GREATER -1)
    set(checks --checks)
  endif()
  add_test(NAME ${name}
           COMMAND ${_REPLAY_PYTHON} ${REPLAY_HOME}/tools/replay_run.py --recording ${recording}
                   --result ${REPLAY_BINARY_DIR}/results/${name}.json ${checks} -- $<TARGET_FILE:${name}>
           WORKING_DIRECTORY ${_REPLAY_PROJECT}/${cwd})

  # What replay_build.py builds, stage by stage.
  set(code_json "")
  foreach(code ${buildable})
    _replay_json(quoted "${code}")
    list(APPEND code_json "${quoted}")
  endforeach()
  string(JOIN ", " code_json ${code_json})
  _replay_json(rec_json "${recording}")
  file(WRITE ${REPLAY_BINARY_DIR}/recordings/${name}.json
       "{\"recording\": ${rec_json}, \"view\": \"${view}\", \"map\": \"${name}_map\", \"code\": [${code_json}], "
       "\"imports\": \"${name}_imports\", \"calibration\": \"replay_calibration_${view}\", \"runner\": \"${name}\"}\n")
endfunction()
