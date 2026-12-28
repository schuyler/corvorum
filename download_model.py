#!/usr/bin/env python3
"""
Pre-download BirdNET model for Docker image build.
This ensures the model is cached in the image at build time.
"""

print("=== BirdNET Model Download Script ===")

import sys
print(f"Python version: {sys.version}")

print("Importing birdnet...")
from birdnet.acoustic.models.v2_4.tf import AcousticTFDownloaderV2_4

print("birdnet imported successfully")
print("Calling get_model_path_and_labels...")

try:
    # Download and cache the model and labels for en_us with fp32 precision
    # The downloader checks if the model exists and downloads if needed
    model_path, labels = AcousticTFDownloaderV2_4.get_model_path_and_labels('en_us', 'fp32')
    
    print(f'✓ BirdNET model download completed')
    print(f'  Model path: {model_path}')
    print(f'  Number of species labels: {len(labels)}')
    print("=== Download successful ===")
    
except Exception as e:
    print(f'✗ BirdNET model download failed: {e}')
    import traceback
    traceback.print_exc()
    sys.exit(1)
