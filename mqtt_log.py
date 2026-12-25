"""Subscribe to an MQTT topic and log every message."""

import argparse
import logging

import paho.mqtt.client as mqtt

p = argparse.ArgumentParser()
p.add_argument("--host", required=True)
p.add_argument("--port", type=int, default=1883)
p.add_argument("--topic", default="crowmic/light")
args = p.parse_args()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")


def on_connect(client, userdata, flags, reason_code, properties):
    logging.info("connected to %s:%d (%s)", args.host, args.port, reason_code)
    client.subscribe(args.topic)


def on_message(client, userdata, msg):
    logging.info("%s %s", msg.topic, msg.payload.decode(errors="replace"))


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.on_connect = on_connect
client.on_message = on_message
client.connect(args.host, args.port)
client.loop_forever()
