NS3_VERSION="ns-3.31"

# Usage help
if [ "$1" == "--help" ]; then
  echo "Usage: bash build.sh [--help, --debug_all, --debug_minimal, --optimized, --optimized_with_tests]"
  exit 0
fi

# Extract copy of ns-3
echo "Unzipping clean ns-3 (no overwrites)"
unzip ${NS3_VERSION}.zip || exit 1
cp -r ${NS3_VERSION}/* simulator/ || exit 1
rm -r ${NS3_VERSION} || exit 1
cd simulator || exit 1

# Update the basic-sim module
echo "Updating git submodules"
git submodule update --init || exit 1

# Portability fixes (macOS / clang / Python 3.12+), see ../compat/
echo "Applying portability fixes"

# basic-sim (third-party submodule) fixes: missing #include <map>, std::string passed to a
# printf-style function (crashes with clang), and TCP flow logs kept open instead of reopened per line
BASIC_SIM_PATCH=../../../compat/basic-sim.patch
if ! git -C contrib/basic-sim apply --reverse --check ${BASIC_SIM_PATCH} 2>/dev/null; then
  # Not (fully) applied yet: undo any older version of the patch on the files it touches, then apply
  git -C contrib/basic-sim checkout -- $(git -C contrib/basic-sim apply --numstat ${BASIC_SIM_PATCH} | cut -f3) || exit 1
  git -C contrib/basic-sim apply ${BASIC_SIM_PATCH} || exit 1
fi

# waf 2.0.18 imports the 'imp' module, which Python 3.12 removed; waf finds this shim next to itself
if ! python3 -c "import imp" 2>/dev/null; then
  cp ../compat/imp.py imp.py || exit 1
fi

# macOS filesystems are case-insensitive: ns-3's VERSION file shadows the C++ <version> header
EXTRA_CONFIGURE_FLAGS=""
GCOV_FLAG="--enable-gcov"
if [ "$(uname)" == "Darwin" ]; then
  if [ -f VERSION ]; then
    mv VERSION VERSION_NS3 || exit 1
  fi
  sed -i '' 's/open("VERSION", "rt")/open("VERSION_NS3", "rt")/' wscript || exit 1
  # Apple clang flags deprecated std library use in ns-3.31 itself; gcov flags are GCC-only
  EXTRA_CONFIGURE_FLAGS="--disable-werror --disable-python"
  GCOV_FLAG=""
fi

# Configure the build
if [ "$1" == "--debug_all" ]; then
  ./waf configure --build-profile=debug --enable-mpi --enable-examples --enable-tests ${GCOV_FLAG} ${EXTRA_CONFIGURE_FLAGS} --out=build/debug_all || exit 1

elif [ "$1" == "--debug_minimal" ]; then
  ./waf configure --build-profile=debug --enable-mpi ${EXTRA_CONFIGURE_FLAGS} --out=build/debug_minimal || exit 1

elif [ "$1" == "--optimized" ]; then
  ./waf configure --build-profile=optimized --enable-mpi ${EXTRA_CONFIGURE_FLAGS} --out=build/optimized || exit 1

elif [ "$1" == "--optimized_with_tests" ]; then
  ./waf configure --build-profile=optimized --enable-mpi --enable-tests ${EXTRA_CONFIGURE_FLAGS} --out=build/optimized_with_tests || exit 1

elif [ "$1" == "" ]; then
  # Default is debug_all
  ./waf configure --build-profile=debug --enable-mpi --enable-examples --enable-tests ${GCOV_FLAG} ${EXTRA_CONFIGURE_FLAGS} --out=build/debug_all || exit 1

else
  echo "Invalid build option: $1"
  echo "Usage: bash build.sh [--debug_all, --debug_minimal, --optimized, --optimized_with_tests]"
  exit 1
fi

# Perform the build
./waf -j4 || exit 1
