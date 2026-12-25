// Copy this file to config.h and fill in your values.
#pragma once

#define WIFI_SSID "your-ssid"
#define WIFI_PASSWORD "your-password"

// An IP address or a hostname your router's DNS resolves.
#define SERVER_HOST "192.168.1.10"
#define SERVER_PORT 8765

#define I2S_SCK_PIN 2
#define I2S_WS_PIN 5
#define I2S_SD_PIN 4

// An IP address or a hostname your router's DNS resolves.
#define MQTT_HOST "192.168.1.11"
#define MQTT_PORT 1883
#define MQTT_TOPIC "crowmic/light"

#define I2C_SDA_PIN 12
#define I2C_SCL_PIN 13

// Stream a 1 kHz tone instead of microphone audio.
// #define TEST_TONE
