#!/usr/bin/env bash
# Slum Art Suite - 1-Click Automated Setup for Mac / Linux
set -e

echo "================================================================="
echo "  SLUM ART AUTONOMOUS PRODUCTION HUB - 1-CLICK SETUP"
echo "================================================================="

# Check Python 3.10+
if ! command -v python3 &> /dev/null; then
    echo "Error: Python 3 is not installed. Please install Python 3.10 or higher."
    exit 1
fi

# Check / Install FFmpeg
if ! command -v ffmpeg &> /dev/null; then
    echo "Installing FFmpeg..."
    if [[ "$OSTYPE" == "darwin"* ]]; then
        brew install ffmpeg || echo "Please install brew and ffmpeg manually."
    elif [[ "$OSTYPE" == "linux-gnu"* ]]; then
        sudo apt update && sudo apt install -y ffmpeg || echo "Please install ffmpeg manually."
    fi
fi

# Create Virtual Environment
if [ ! -d "venv" ]; then
    echo "Creating virtual environment (venv)..."
    python3 -m venv venv
fi

# Activate Virtual Environment
source venv/bin/activate

# Install dependencies
echo "Installing Python dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Platform-specific MLX installation (Apple Silicon Macs only)
if [[ "$OSTYPE" == "darwin"* ]] && [[ $(uname -m) == "arm64" ]]; then
    echo "Apple Silicon detected: installing MLX for local Llama-3.2-3B..."
    pip install mlx mlx-lm || true
fi

echo ""
echo "================================================================="
echo "  SETUP COMPLETE!"
echo "  To launch the studio and fleet master, run:"
echo "    source venv/bin/activate && python3 main.py web --port 8001"
echo "================================================================="
