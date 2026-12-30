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
| SCK | GPIO 2, through a 47 ohm series resistor |
| WS | GPIO 5 |
| SD | GPIO 4 |
| L/R | GND |
| VDD | 3V3, with a 10 uF capacitor across VDD and GND |
| GND | GND |

A GY-302 (BH1750) light sensor goes on I2C:

| GY-302 | ESP32-S3-Zero |
|---|---|
| VCC | 3V3 |
| GND | GND |
| SCL | GPIO 13 |
| SDA | GPIO 12 |
| ADDR | open (address 0x23) |

`docs/crow-mic-wiring-sheet.pdf` has the drawing. The GPIOs are the defaults in `firmware/include/config.example.h`; change them there if you wire it differently.

### Firmware

Needs [PlatformIO](https://platformio.org/). `platformio.ini` targets the S3-Zero: 4 MB flash, with serial output over its native USB port, and the CPU at 80 MHz, which is plenty for streaming and keeps the chip cooler. Another ESP32-S3 board needs its own `board` and flash settings there. From `firmware/`:

```
cp include/config.example.h include/config.h
$EDITOR include/config.h
pio run -t upload
```

If the first upload doesn't find the board, hold BOOT while plugging it in. `config.h` is gitignored. Set the Wi-Fi credentials and `SERVER_HOST`, an IP address or a hostname your router's DNS resolves. `SERVER_PORT` must match the server's `--port`. `MQTT_HOST` (likewise), `MQTT_PORT` and `MQTT_TOPIC` say where the light readings go (see [Light sensor](#light-sensor)), and `I2C_SDA_PIN` and `I2C_SCL_PIN` are the BH1750 pins.

The board sends UDP datagrams of 700 samples each: 16-bit little-endian mono PCM at 48 kHz, with no header. It reconnects to Wi-Fi on its own, and since there's no connection state, restarting the server needs no action on the board.

### Test tone

To check the Wi-Fi and UDP path with no microphone attached, uncomment `TEST_TONE` in `config.h` and upload. The node then sends a 1 kHz tone instead of microphone audio. Point `SERVER_HOST` at the machine running this script, which saves five seconds of what arrives to `tone.wav`:

```python
import socket, wave

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind(("", 8765))
want = 48000 * 5 * 2
pcm = b""
while len(pcm) < want:
    pcm += sock.recv(2048)

with wave.open("tone.wav", "wb") as w:
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(48000)
    w.writeframes(pcm[:want])
```

Use your `SERVER_PORT` in place of 8765 if you changed it. On macOS, the firewall may ask whether to allow Python to accept incoming connections; say yes. Comment `TEST_TONE` out again for real use.

### Light sensor

Every 10 seconds the node reads the BH1750 and publishes the lux value as a plain number (for example `12.4`) to the MQTT topic, QoS 0, not retained. The sensor saturates near 54,600 lux, so direct sun reads low. Homebridge shows the value as a light sensor; nothing logs it. The node publishes nothing else, and a stalled or absent broker doesn't interrupt the audio stream.

The onboard LED glows dim blue while the reading is between 10 and 1000 lux, which means the room lights are on: the sensor reads through the box's window, so a dimly lit room reads around 20 lux and an overhead light around 45. It's off when the room is darker than that or brighter (daylight can push it over), or when the sensor read fails. It follows every reading, broker or no broker. A room that sits right at 10 or 1000 lux can make it flick on and off every 10 seconds.

On a Debian host, install Mosquitto:

```
sudo apt install mosquitto
```

Mosquitto 2 listens only on localhost and refuses anonymous clients by default. Put this in `/etc/mosquitto/conf.d/crowmic.conf`:

```
listener 1883
allow_anonymous true
```

Then `sudo systemctl restart mosquitto`. That leaves the broker open to the whole LAN, which fits the same trusted single-node assumption as the audio socket.

Install `homebridge-mqttthing` through the Homebridge UI and add an accessory:

```json
{
  "accessory": "mqttthing",
  "type": "lightSensor",
  "name": "Crow Mic Light",
  "url": "mqtt://192.168.1.11:1883",
  "topics": {
    "getCurrentAmbientLightLevel": "crowmic/light"
  }
}
```

`url` is the broker, matching `MQTT_HOST` and `MQTT_PORT`; the topic matches `MQTT_TOPIC`.

### Server

The server runs natively on Linux, with Python 3.11 to 3.13.

On Debian 13 (where it's tested), `deploy/install.sh` sets it up as a systemd service. As root:

```
curl -fsSL https://raw.githubusercontent.com/schuyler/corvorum/main/deploy/install.sh | bash
```

A bare image may need `apt-get update && apt-get install curl` first, and `curl ... | sudo bash` works if you'd rather not be root. The script clones the repo to `/opt/corvorum` with a venv inside it, creates a `corvorum` system user whose home, `/var/lib/corvorum`, holds the archive (`/var/lib/corvorum/archive`) and BirdNET's model, and installs a systemd unit named `corvorum`. The archive is readable by every user on the host; new files are `rw-rw-r--`, and each run of the script applies those modes to what's already there.

On the first run it leaves the service off. Put `NTFY_URL`, `NTFY_TOKEN` and, optionally, `SERVER_OPTS` (any other `server.py` options, such as `--batch-seconds 30`) in `/etc/corvorum/env`, which is root-only and never overwritten, then `systemctl enable --now corvorum`. The first start downloads BirdNET's model (about 57 MB), so it needs the network then.

Rerunning the same command upgrades to the latest `main` and restarts the service, keeping the config and archive. Logs are in `journalctl -u corvorum`.

To run it by hand instead:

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
| `--notify-threshold` | 0.6 | Minimum confidence for a notification |
| `--notify-start` | 08:30 | Start of the daily window in which notifications are sent (HH:MM, server local time) |
| `--notify-end` | 15:30 | End of that window, exclusive; not before `--notify-start` |
| `--cooldown-minutes` | 10 | Minimum time between notifications |
| `--clip-minutes` | 15 | Minimum time between routine clips |
| `--archive-dir` | `archive` | Where detections and clips are written |

**Batches.** Each BirdNET call has a fixed overhead, so the server collects `--batch-seconds` of audio per call, analyzed in 3-second windows that overlap by 1.5 seconds. Detection latency is about one batch length. If a batch takes longer to analyze than to record, the server falls behind real time and its queue grows without bound; raise `--batch-seconds` until it keeps up on your host. The symptoms are notifications arriving later and later after the actual calls, and the server's memory growing. If the stream stops for 2 seconds, the audio left over is analyzed immediately.

**Notification filters.** Every detection at `--threshold` or above is archived, but only those at `--notify-threshold` or above, heard inside the `--notify-start`/`--notify-end` window, can send a notification. The window repeats every day and can't cross midnight. It uses the server's timezone, which is often UTC in an LXD container; if so, fix it with `timedatectl set-timezone` and restart the server.

**Cooldown.** A bout of cawing produces many detections, and all of them are archived, but only the first one that passes the filters sends a notification; the next one is allowed after `--cooldown-minutes`. If the ntfy POST fails, the error is logged and the next detection tries again.

**Archive.** Under `--archive-dir` (`/var/lib/corvorum/archive` if you used the installer):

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
