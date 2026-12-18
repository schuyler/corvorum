# Corvorum

It detects the presence of crows.

It uses [BirdNET](https://github.com/birdnet-team/birdnet) to listen for American Crows in audio files, a local microphone, or a UDP audio stream from an ESP32-S3 with a microphone out in the yard.

## Files and microphone

BirdNET's `predict()` doesn't run natively on macOS, so there it runs in Docker:

```
docker build -t corvorum:latest .
docker run --rm -v "$(pwd)/samples:/app/samples" corvorum:latest samples/crows/*
```

On Linux you can just `pip install -r requirements.txt` and run `python detector.py [files...]`. With no arguments it listens to the default microphone (via `sounddevice`, so it needs PortAudio) until you hit Ctrl+C.

## Streaming

A [Waveshare ESP32-S3-Zero](https://www.waveshare.com/wiki/ESP32-S3-Zero) with an INMP441 I2S microphone sends audio over Wi-Fi to `server.py`, which runs BirdNET on it, archives what it hears, and posts to an [ntfy](https://ntfy.sh) topic when it hears a crow. It's built for one node on a trusted LAN: no authentication, no encryption.

### Hardware

| INMP441 | ESP32-S3-Zero |
|---|---|
| SCK | GPIO 5 |
| WS | GPIO 4 |
| SD | GPIO 6 |
| L/R | GND |
| VDD | 3V3 |
| GND | GND |

The GPIOs are the defaults in `firmware/include/config.example.h`; change them there if you wire it differently.

### Firmware

Needs [PlatformIO](https://platformio.org/). `platformio.ini` targets the S3-Zero: 4 MB flash, with serial output over its native USB port. Another ESP32-S3 board needs its own `board` and flash settings there. From `firmware/`:

```
cp include/config.example.h include/config.h
$EDITOR include/config.h
pio run -t upload
```

If the first upload doesn't find the board, hold BOOT while plugging it in. `config.h` is gitignored. Set the Wi-Fi credentials and `SERVER_HOST`, which must be an IP address, not a hostname. `SERVER_PORT` must match the server's `--port`.

The board sends UDP datagrams of 700 samples each: 16-bit little-endian mono PCM at 48 kHz, with no header. It reconnects to Wi-Fi on its own, and since there's no connection state, restarting the server needs no action on the board.

### Server

The server runs natively on Linux, with Python 3.11:

```
pip install -r requirements.txt
NTFY_TOKEN=... python server.py --ntfy-url https://ntfy.example.com/crows
```

`NTFY_TOKEN` is sent as a bearer token. Options:

| Option | Default | |
|---|---|---|
| `--ntfy-url` | required | URL to POST notifications to |
| `--port` | 8765 | UDP port to listen on, all interfaces |
| `--threshold` | 0.35 | Minimum BirdNET confidence for a detection |
| `--batch-seconds` | 15 | Audio accumulated per BirdNET call; a positive multiple of 1.5 |
| `--cooldown-minutes` | 10 | Minimum time between notifications |
| `--clip-minutes` | 15 | Minimum time between routine clips |
| `--archive-dir` | `archive` | Where detections and clips are written |

**Batches.** Each BirdNET call has a fixed overhead, so the server collects `--batch-seconds` of audio per call, analyzed in 3-second windows that overlap by 1.5 seconds. Detection latency is about one batch length. If a batch takes longer to analyze than to record, the server falls behind real time and its queue grows without bound; raise `--batch-seconds` until it keeps up on your host. The symptoms are notifications arriving later and later after the actual calls, and the server's memory growing. If the stream stops for 2 seconds, the audio left over is analyzed immediately.

**Cooldown.** A bout of cawing produces many detections, and all of them are archived, but only the first sends a notification; the next one is allowed after `--cooldown-minutes`. If the ntfy POST fails, the error is logged and the next detection tries again.

**Archive.** Under `--archive-dir`:

- `detections/YYYYMMDD-HHMMSS_0.87.wav` is the audio of each detection: its start time and BirdNET's confidence.
- `clips/YYYYMMDD-HHMMSS.wav` is an ordinary 3-second clip saved every `--clip-minutes` whether or not anything was detected, so you can hear what the microphone hears and compare placements.

Times are the server's local time, estimated from when the audio arrived.

### Troubleshooting

- Silence from the microphone usually means the L/R channel is mismatched. Tie L/R to GND, or swap `ONLY_LEFT` for `ONLY_RIGHT` in `firmware/src/main.cpp`.
- BirdNET won't run natively on macOS. Use Docker for files there; the streaming server is Linux-only.

## Tests

```
pip install -r requirements.txt -r requirements-dev.txt
pytest
```

The end-to-end BirdNET tests run only on Linux, and only if `samples/` exists. It's gitignored; put MP3s in `samples/crows/` and `samples/sparrows/`. The rest of the tests use a stand-in classifier and run anywhere.
