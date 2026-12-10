# Main information
echo "Hypatia: build"
echo ""
echo "It is highly recommend you use a recent Linux operating system (e.g., Ubuntu 20 or higher)."
echo "Python version 3.7+ is required."
echo ""

# ns3-sat-sim
echo "Building ns3-sat-sim..."
cd ns3-sat-sim || exit 1
# Can be skipped by travis as building is also called in running of tests
if [ "$1" != "--travis" ]; then
  # Optimized build: experiments run ~4x faster than with --debug_all (same model, minus debug-only checks).
  # ./waf --run uses whichever profile was configured last; hypatia_run_tests.sh configures
  # debug_all for its tests, so re-run this script afterwards before running experiments.
  bash build.sh --optimized || exit 1
  # For debugging (asserts, logging, coverage): bash build.sh --debug_all || exit 1
fi
cd .. || exit 1

# satgenpy
echo "Nothing to build for satgenpy."

# satviz
echo "Nothing to build for satviz."

# paper
echo "Nothing to build for paper."

# Confirmation build is finished
echo ""
echo "Hypatia modules have been built."
