"""
Crow Detection Monitor using BirdNET

Monitors audio for American Crow vocalizations and triggers a callback when detected.
"""

from pathlib import Path
from datetime import datetime
from typing import Callable
import tempfile
import logging

import birdnet
import soundfile as sf
import numpy as np

# Create our own logger - don't touch root logger or add handlers
# This avoids interfering with BirdNET's logging expectations
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class CrowMonitor:
    """Monitors audio for crow detections"""
    
    # Target species - just crows
    CROW_SPECIES = ["Corvus brachyrhynchos_American Crow"]  # American Crow
    # Add ravens if desired: ["Corvus brachyrhynchos", "Corvus corax"]
    
    def __init__(
        self,
        on_crow_detected: Callable[[dict], None],
        confidence_threshold: float = 0.35
    ):
        """
        Initialize crow monitor
        
        Args:
            on_crow_detected: Callback function called when crow detected
            confidence_threshold: Minimum confidence (0-1) to trigger detection
        """
        self.on_crow_detected = on_crow_detected
        self.confidence_threshold = confidence_threshold
        self.model = birdnet.load("acoustic", "2.4", "tf", lang="en_us")
        
        # Don't load model here - load fresh for each file to avoid BirdNET logging conflicts
        logger.info("Crow monitor initialized")
    
    def process_audio_file(self, audio_path: Path) -> bool:
        """
        Process an audio file for crow detection
        
        Args:
            audio_path: Path to audio file (WAV, FLAC, OGG, AIFF)
            
        Returns:
            True if crow detected, False otherwise
            
        Note:
            You may see "AssertionError" messages in stderr from BirdNET's internal
            logging when processing multiple files. This is a known issue in BirdNET's
            logging setup (it asserts logger handlers are empty, but they persist across
            calls). These errors are cosmetic and don't affect functionality.
        """
        # Clear the birdnet-file-writer logger handlers to avoid assertion errors
        logging.getLogger("birdnet-file-writer").handlers.clear()
        
        # Run prediction with crow species filter
        predictions_result = self.model.predict(
            str(audio_path),
            custom_species_list=self.CROW_SPECIES
        )
        
        # Convert PredictionResult to DataFrame
        predictions = predictions_result.to_dataframe()
        
        # Filter by confidence threshold
        detections = predictions[
            predictions['confidence'] >= self.confidence_threshold
        ]
        
        # Process each detection
        crow_detected = False
        for _, row in detections.iterrows():
            crow_detected = True
            
            detection = {
                'timestamp': datetime.now(),
                'species': row['species_name'],
                'common_name': row['species_name'],
                'confidence': row['confidence'],
                'start_time': row['start_time'],
                'end_time': row['end_time'],
                'audio_file': str(audio_path)
            }
            
            logger.info(
                f"Crow detected! Confidence: {row['confidence']:.2f}, "
                f"Time: {row['start_time']:.1f}-{row['end_time']:.1f}s"
            )
            
            # Trigger callback
            self.on_crow_detected(detection)
        
        return crow_detected
    
    def process_audio_chunk(
        self,
        audio_data,
        sample_rate: int = 48000
    ) -> bool:
        """
        Process raw audio data chunk
        
        Args:
            audio_data: Raw audio as bytes or numpy array
            sample_rate: Audio sample rate in Hz (default 48000)
            
        Returns:
            True if crow detected, False otherwise
        """
        # Convert bytes to numpy array if needed
        if isinstance(audio_data, bytes):
            audio_array = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            audio_array = audio_data
        
        # Write to temporary WAV file (BirdNET requires file path)
        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp:
            tmp_path = Path(tmp.name)
            sf.write(tmp_path, audio_array, sample_rate)
        
        try:
            return self.process_audio_file(tmp_path)
        finally:
            # Clean up temporary file
            tmp_path.unlink(missing_ok=True)


# Example callback function
def my_crow_callback(detection: dict):
    """Called when crow is detected"""
    print(f"\n🐦‍⬛ CROW ALERT!")
    print(f"  Species: {detection['common_name']}")
    print(f"  Confidence: {detection['confidence']:.1%}")
    print(f"  Time in clip: {detection['start_time']:.1f}s - {detection['end_time']:.1f}s")
    print(f"  Detected at: {detection['timestamp']}")
    
    # Add your custom logic here:
    # - Send notification
    # - Save audio segment
    # - Trigger recording
    # - Log to database
    # etc.

if __name__ == "__main__":
    # Must have at least one file provided on the command line
    import sys
    if len(sys.argv) < 1:
        print("Usage: python detector.py <audio_file.wav> ...")
        sys.exit(1)

    # Initialize monitor
    monitor = CrowMonitor(
        on_crow_detected=my_crow_callback,
        confidence_threshold=0.35
    )
    
    for audio_file in sys.argv[1:]:
        path = Path(audio_file)
        if not path.exists():
            print(f"File not found: {path}")
            continue
        
        print(f"Processing {path}...")
        detected = monitor.process_audio_file(path)
        if not detected:
            print("No crows detected.")
