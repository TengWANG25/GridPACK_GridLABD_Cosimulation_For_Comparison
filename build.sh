mkdir -p build  # Make a dictionary named build. “don’t error if it already exists.”
rm -rf build/* # Remove all files in the build directory.
cd build    # Change directory to build.

cmake ..    # Run cmake on the parent directory (.. means parent directory).
make -j10    # Run make with 10 parallel jobs.