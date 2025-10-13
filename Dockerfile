# Minimal Dockerfile for running corvorum on Linux
# Uses an official slim Python image compatible with pyproject.toml's Python range

FROM python:3.11-slim

# Prevents Python from writing .pyc files and buffering stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Create and use app directory
WORKDIR /app

# Install build dependencies for packages that may need compilation and git for pip+git installs
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    git \
    python3-dev \
    libatlas-base-dev \
    libsndfile1 \
    ffmpeg \
  && rm -rf /var/lib/apt/lists/*

# Copy project files except samples (will be mounted at runtime)
COPY pyproject.toml /app/
COPY requirements.txt /app/

# Install package dependencies
RUN pip install --upgrade pip setuptools wheel \
  && pip install -r requirements.txt

# Set cache location BEFORE downloading model so it's consistent everywhere
ENV XDG_CACHE_HOME=/app/.cache

# Pre-create cache directory with world-writable permissions so any user can access it
RUN mkdir -p /app/.cache && chmod -R 777 /app/.cache

# Copy model download script ONLY (not detector.py yet)
COPY download_model.py /app/

# Download BirdNET model at build time so it's cached in the image
# This layer won't be rebuilt unless download_model.py changes
RUN python download_model.py

# Install application files (detector.py and any other .py files)
# Changes to detector.py won't invalidate the model download layer above
COPY detector.py /app/

# Default workdir
WORKDIR /app

# Default entrypoint: run detector.py (can be overridden)
ENTRYPOINT ["python","detector.py"]
