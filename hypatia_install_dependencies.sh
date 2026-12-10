# Main information
echo "Hypatia: installing dependencies"
echo ""
echo "Supported: a recent Linux (e.g., Ubuntu 20 or higher) or macOS with Homebrew."
echo "Python version 3.7+ is required."
echo ""

# macOS uses Homebrew instead of apt-get
if [ "$(uname)" == "Darwin" ]; then
  IS_MAC=1
else
  IS_MAC=0
fi

# General
if [ $IS_MAC -eq 1 ]; then
  brew update || exit 1
else
  sudo apt-get update || exit 1
fi

# satgenpy
echo "Installing dependencies for satgenpy..."
pip install numpy scipy astropy ephem networkx sgp4 geopy matplotlib statsmodels || exit 1
if [ $IS_MAC -eq 1 ]; then
  brew install proj geos || exit 1
else
  sudo apt-get install libproj-dev proj-data proj-bin libgeos-dev || exit 1
fi
# Mac alternatives (to be able to pip install cartopy)
# brew install proj geos
# export CFLAGS=-stdlib=libc++
# MACOSX_DEPLOYMENT_TARGET=10.14
pip install git+https://github.com/snkas/exputilpy.git@v1.6 || exit 1
pip install cartopy || exit 1

# ns3-sat-sim
echo "Installing dependencies for ns3-sat-sim..."
if [ $IS_MAC -eq 1 ]; then
  brew install open-mpi lcov gnuplot || exit 1
else
  sudo apt-get -y install openmpi-bin openmpi-common openmpi-doc libopenmpi-dev lcov gnuplot || exit 1
fi
pip install numpy statsmodels || exit 1
pip install git+https://github.com/snkas/exputilpy.git@v1.6 || exit 1
git submodule update --init --recursive || exit 1

# satviz
echo "There are currently no dependencies for satviz."

# paper
echo "Installing dependencies for paper..."
pip install numpy || exit 1
pip install git+https://github.com/snkas/exputilpy.git@v1.6 || exit 1
pip install git+https://github.com/snkas/networkload.git@v1.3 || exit 1
if [ $IS_MAC -eq 0 ]; then
  sudo apt-get install gnuplot
fi

# Confirmation dependencies are installed
echo ""
echo "Hypatia dependencies have been installed."
