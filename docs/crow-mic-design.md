# Crow mic: hardware and wiring reference

The crow mic is an ESP32-S3-Zero node with an INMP441 microphone and a BH1750 light sensor: it streams audio to the detector host and publishes light readings to Homebridge. The wiring sheet is `docs/crow-mic-wiring-sheet.pdf`; setup and operation are in the README.

```
INMP441 --I2S--> ESP32-S3-Zero --Wi-Fi, UDP, raw PCM--> detector host
BH1750  --I2C--> ESP32-S3-Zero --Wi-Fi, MQTT--> Mosquitto --> Homebridge
```

## Parts

| Part | Notes |
|---|---|
| Waveshare ESP32-S3-Zero | Standard ESP32-S3FH4R2: 4 MB flash, 2 MB quad PSRAM |
| INMP441 breakout | Common round module, about 14 mm across |
| GY-302 | BH1750 breakout |
| 47 ohm resistor | In series with SCK, at the Zero |
| 10 uF capacitor | Across the mic's VDD and GND |

## Pin map

This matches the wiring sheet and `firmware/include/config.example.h`, except for the LED: the firmware drives it, and the wiring sheet's "keep off" for GPIO21 is out of date.

| Signal | GPIO | Connects to | Notes |
|---|---|---|---|
| I2S BCLK | 2 | INMP441 SCK | Through 47 ohm |
| I2S DIN | 4 | INMP441 SD | Input to the ESP32 |
| I2S WS | 5 | INMP441 WS | |
| I2C SCL | 13 | BH1750 SCL | |
| I2C SDA | 12 | BH1750 SDA | |
| LED | 21 | Onboard WS2812 | On the Zero itself; set in `main.cpp`, not `config.h` |
| 3V3 | - | Mic VDD, BH1750 VCC | |
| GND | - | Mic GND, mic L/R, BH1750 GND | L/R to GND selects the left slot |

BH1750 ADDR is left open, giving address `0x23`. I2S MCLK is unused.

## Pins to avoid

| GPIO | Reason |
|---|---|
| 0, 3, 45 | Strapping pins |
| 19, 20 | Native USB |
| 26-32 | In-package flash and PSRAM |
| 33-37 | Not broken out |
| 43, 44 | UART0; 43 emits boot messages |

## Electrical limits

- The INMP441's absolute maximum supply is 3.63 V. Never connect it to 5V.
- Don't drive SCK or WS while the mic is unpowered.
- The Zero's 5V pin connects straight to USB VBUS with no diode. Never feed it while USB is plugged in.

## Physical layout

- The mic is on the underside, with its sound hole facing down. The Zero and light sensor are on top.
- The light sensor looks up through a clear or diffusing window, so absolute lux needs a correction factor.
- The box is plastic. Keep wiring away from the antenna, at the end opposite USB.
- A heat pump may be nearby, so expect intermittent fan and compressor noise.

## INMP441

- Philips I2S, 24-bit two's complement, MSB first, left-aligned in a 32-bit slot.
- Needs exactly 64 SCK cycles per frame, so the slot must be 32 bits wide. 16-bit slots break this.
- SCK must be 0.5-3.2 MHz. At 48 kHz it is 3.072 MHz.
- Output is zero for the first 2^18 SCK cycles after power-up, about 85 ms at 48 kHz.
- Full scale is 120 dB SPL. Self-noise is about 33 dBA, or roughly -87 dBFS.

## Audio settings

The CPU runs at 80 MHz, the lowest clock Wi-Fi supports, to keep the chip cooler. I2S and the LED's RMT driver are clocked independently of the CPU. The firmware uses the legacy ESP-IDF I2S driver through the Arduino core: 48 kHz, 32-bit slot, left channel only, no MCLK. The driver has 16 DMA buffers of 700 frames each, about 233 ms in total, which is the slack before samples drop if the main loop stalls.

Each read of 700 frames is converted to 16 bits by taking the top 16 bits of each 32-bit sample, with no gain on the device, and sent as one UDP datagram of 1400 bytes: little-endian mono PCM, no header. 16-bit quantization noise sits about 11 dB below the mic's own noise, so this costs around 0.3 dB. Gain, if any, is applied on the server.

## BH1750

I2C at 100 kHz, address `0x23`. The firmware uses one-time H-resolution mode with the default MTreg of 69: 1 lx resolution, with a conversion that takes up to 180 ms. It starts a conversion, waits 200 ms, then reads. It does this every 10 seconds whether or not Wi-Fi and the broker are up, and sets the LED from the reading before trying to publish.

```
lux = raw / 1.2
```

The 16-bit raw value saturates at 65535, which is about 54,600 lux. Direct sun exceeds that.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| All zeros | Wrong slot, floating L/R, or SCK and WS swapped |
| Stuck at one extreme | SD or a clock wire disconnected |
| Wrong pitch or speed | Sample rate mismatch |
| Regular dropouts | Wi-Fi power saving on, or DMA buffers too small |
| 100 Hz buzz | Radio bursts reaching the mic supply |
| BH1750 not found | SCL and SDA swapped, or ADDR high (`0x5C`) |
