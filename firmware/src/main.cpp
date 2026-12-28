#include <Arduino.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <Wire.h>
#include <BH1750.h>
#include <PubSubClient.h>
#include <driver/i2s.h>

#include "config.h"

constexpr size_t FRAMES = 700;
constexpr uint32_t RECONNECT_AFTER_MS = 10000;

constexpr uint32_t LIGHT_PERIOD_MS = 10000;
constexpr uint8_t LED_PIN = 21;
constexpr float LED_MIN_LUX = 10;
constexpr float LED_MAX_LUX = 1000;
constexpr uint8_t LED_BLUE_LEVEL = 16;  // of 255

WiFiUDP udp;
IPAddress serverIp;
uint32_t disconnectedSince = 0;

WiFiClient mqttNet;
PubSubClient mqtt(mqttNet);
BH1750 lightMeter(0x23);

void lightTask(void *) {
  for (;;) {
    TickType_t cycleStart = xTaskGetTickCount();

    float lux = -1;
    if (lightMeter.configure(BH1750::ONE_TIME_HIGH_RES_MODE)) {
      vTaskDelay(pdMS_TO_TICKS(200));  // conversion takes up to 180 ms; readLightLevel() doesn't wait
      lux = lightMeter.readLightLevel();
    }
    if (lux < 0) Serial.println("BH1750 read failed");

    bool roomLit = lux >= LED_MIN_LUX && lux <= LED_MAX_LUX;
    neopixelWrite(LED_PIN, 0, 0, roomLit ? LED_BLUE_LEVEL : 0);

    if (WiFi.status() == WL_CONNECTED && (mqtt.connected() || mqtt.connect("crowmic"))) {
      mqtt.loop();
      if (lux >= 0) {
        char payload[16];
        snprintf(payload, sizeof(payload), "%.1f", lux);
        mqtt.publish(MQTT_TOPIC, payload);
      }
    }
    vTaskDelayUntil(&cycleStart, pdMS_TO_TICKS(LIGHT_PERIOD_MS));
  }
}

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

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // modem sleep stalls the stream
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setSocketTimeout(4);  // the CONNACK wait never yields; it must end before the 5 s task watchdog
  Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN, 100000);
  xTaskCreatePinnedToCore(lightTask, "light", 4096, NULL, 1, NULL, 0);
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
    serverIp = IPAddress();
    return;  // keep draining I2S, don't send
  }

  disconnectedSince = millis();

  if ((uint32_t)serverIp == 0) {
    static uint32_t lastResolve = -RECONNECT_AFTER_MS;
    if (millis() - lastResolve < RECONNECT_AFTER_MS) return;
    lastResolve = millis();
    if (!WiFi.hostByName(SERVER_HOST, serverIp)) return;
  }

  // INMP441 data is 24 bits left-justified in a 32-bit slot; the top 16 fit int16.
  // Shifting by 14 instead of 16 adds 12 dB; louder samples clip instead of wrapping.
  for (size_t i = 0; i < FRAMES; i++) pcm[i] = (int16_t)constrain(raw[i] >> 14, -32768, 32767);

#ifdef TEST_TONE
  static uint32_t tonePhase = 0;
  for (size_t i = 0; i < FRAMES; i++) {
    pcm[i] = (int16_t)(16384 * sinf(2 * PI * (tonePhase++ % 48) / 48));  // 1 kHz at 48 kHz
  }
#endif

  udp.beginPacket(serverIp, SERVER_PORT);
  udp.write((const uint8_t *)pcm, sizeof(pcm));  // ESP32 is little-endian
  udp.endPacket();
}
