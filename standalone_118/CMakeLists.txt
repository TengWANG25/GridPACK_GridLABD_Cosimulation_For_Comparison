cmake_minimum_required(VERSION 3.21)
project(Tx118Standalone)

enable_language(CXX)

add_executable(tx118_standalone.x
  tx118_standalone.cpp
  ../pf_factory.cpp
  )

target_include_directories(tx118_standalone.x
  PRIVATE
  ${CMAKE_CURRENT_LIST_DIR}/..
  /usr/lib/x86_64-linux-gnu/openmpi/include
  /usr/local/ga-5.8/include
  /usr/local/GridPACK/include
  )

set(LIBRARIES_NAMES
  "mpi"
  "mpi_cxx"
  "petsc"
  "parmetis"
  "boost_random"
  "boost_serialization"
  "boost_mpi"
  "armci"
  "ga"
  "ga++"
  "gridpack_configuration"
  "gridpack_math"
  "gridpack_block_parsers"
  "gridpack_stream"
  "gridpack_components"
  "gridpack_ymatrix_components"
  "gridpack_pfmatrix_components"
  "gridpack_partition"
  "gridpack_parallel"
  "gridpack_dynamic_simulation_full_y_module"
  "gridpack_powerflow_module"
  "gridpack_environment"
  "gridpack_timer"
  )

set(LIBRARIES_FOUND)

foreach(LIBRARY_NAME IN LISTS LIBRARIES_NAMES)
  find_library(LIBRARY_PATH NAMES ${LIBRARY_NAME}
    PATHS
      /usr/local/GridPACK/lib
      /usr/local/ga-5.8/lib
      /usr/local/petsc-3.16.4/lib
      /usr/local/boost-1.78.0/lib
      /usr/lib/x86_64-linux-gnu/openmpi/lib
    NO_CACHE
    NO_DEFAULT_PATH
    )

  if(NOT LIBRARY_PATH)
    message(FATAL_ERROR "Library '${LIBRARY_NAME}' could not be found.")
  endif()

  list(INSERT LIBRARIES_FOUND 0 ${LIBRARY_PATH})
  unset(LIBRARY_PATH)
endforeach()

target_link_libraries(tx118_standalone.x PRIVATE ${LIBRARIES_FOUND})

add_custom_command(
  TARGET tx118_standalone.x POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E copy
    "${CMAKE_CURRENT_LIST_DIR}/118_standalone.xml" "${CMAKE_CURRENT_BINARY_DIR}"
  COMMENT "Copying standalone xml configuration to the build directory"
  )

add_custom_command(
  TARGET tx118_standalone.x POST_BUILD
  COMMAND ${CMAKE_COMMAND} -E copy
    "${CMAKE_CURRENT_LIST_DIR}/../118.raw" "${CMAKE_CURRENT_BINARY_DIR}"
  COMMENT "Copying network file to the build directory"
  )
