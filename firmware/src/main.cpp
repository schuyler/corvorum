#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <driver/i2s.h>

#include "config.h"

constexpr size_t FRAMES = 700;
constexpr uint32_t RECONNECT_AFTER_MS = 10000;

WiFiUDP udp;
IPAddress serverIp;
uint32_t disconnectedSince = 0;

void setup() {
  Serial.begin(115200);

  i2s_config_t i2s_config = {};
  i2s_config.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  i2s_config.sample_rate = 48000;
  i2s_config.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  i2s_config.channel_format = I2S_CHANNEL_FMT_ONLY_LEFT;
  i2s_config.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  i2s_config.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
  i2s_config.dma_buf_count = 16;
  i2s_config.dma_buf_len = FRAMES;
  i2s_config.use_apll = false;
  i2s_driver_install(I2S_NUM_0, &i2s_config, 0, NULL);

  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = I2S_SCK_PIN;
  pins.ws_io_num = I2S_WS_PIN;
  pins.data_out_num = I2S_PIN_NO_CHANGE;
  pins.data_in_num = I2S_SD_PIN;
  i2s_set_pin(I2S_NUM_0, &pins);

  serverIp.fromString(SERVER_HOST);

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // modem sleep stalls the stream
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

void loop() {
  static int32_t raw[FRAMES];
  static int16_t pcm[FRAMES];

  size_t bytesRead = 0;
  i2s_read(I2S_NUM_0, raw, sizeof(raw), &bytesRead, portMAX_DELAY);

  if (WiFi.status() != WL_CONNECTED) {
    if (millis() - disconnectedSince >= RECONNECT_AFTER_MS) {
      Serial.println("Wi-Fi down, reconnecting");
      WiFi.reconnect();
      disconnectedSince = millis();
    }
    return;  // keep draining I2S, don't send
  }

  disconnectedSince = millis();

  // INMP441 data is 24 bits left-justified in a 32-bit slot; the top 16 fit int16.
  for (size_t i = 0; i < FRAMES; i++) pcm[i] = (int16_t)(raw[i] >> 16);

  udp.beginPacket(serverIp, SERVER_PORT);
  udp.write((const uint8_t *)pcm, sizeof(pcm));  // ESP32 is little-endian
  udp.endPacket();
}
