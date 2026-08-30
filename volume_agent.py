#!/usr/bin/env python3
"""MQTT volume agent for a headless macOS music player.

Subscribes to a command topic, drives the system output volume via `osascript`,
publishes state back, and announces itself to Home Assistant through MQTT
discovery. Single file, stdlib + paho-mqtt only.
"""

import argparse
import json
import os
import signal
import ssl
import subprocess
import threading
import time

import paho.mqtt.client as mqtt

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def log(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def sh(args, timeout=5):
    return subprocess.check_output(args, text=True, timeout=timeout).strip()


# --- macOS audio control (no dependencies, uses built-in osascript) ---

def get_volume():
    try:
        return int(sh(["osascript", "-e",
                       "output volume of (get volume settings)"]))
    except Exception as e:  # noqa: BLE001 - never let a probe kill the loop
        log("get_volume failed:", repr(e))
        return None


def set_volume(n):
    n = max(0, min(100, int(round(n))))
    sh(["osascript", "-e", "set volume output volume %d" % n])
    return n


class Agent:
    def __init__(self, cfg):
        self.cfg = cfg
        self.prefix = cfg["prefix"].rstrip("/")
        self.disc = cfg.get("discovery_prefix", "homeassistant")
        self.node = cfg.get("node_id", "macplayer")
        self.poll = float(cfg.get("poll_interval", 3))
        self.last_pub_vol = None
        self._stop = threading.Event()

        cid = cfg.get("client_id", "macplayer-agent")
        try:
            self.c = mqtt.Client(
                client_id=cid,
                callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
            )
        except AttributeError:  # paho-mqtt < 2.0
            self.c = mqtt.Client(client_id=cid)

        self.c.username_pw_set(cfg["username"], cfg["password"])
        if cfg.get("tls", True):
            ca = cfg.get("ca_cert")
            ca_path = None
            if ca:
                ca_path = ca if os.path.isabs(ca) else os.path.join(BASE_DIR, ca)
            self.c.tls_set(ca_certs=ca_path, tls_version=ssl.PROTOCOL_TLS_CLIENT)

        self.c.will_set(self.t("status"), "offline", qos=1, retain=True)
        self.c.reconnect_delay_set(min_delay=1, max_delay=60)
        self.c.on_connect = self._on_connect
        self.c.on_disconnect = self._on_disconnect
        self.c.on_message = self._on_message

    def t(self, *parts):
        return "/".join([self.prefix] + list(parts))

    # --- MQTT callbacks ---

    def _on_connect(self, client, userdata, flags, rc):
        if rc != 0:
            log("connect refused, rc=", rc)
            return
        log("connected to broker")
        client.subscribe(self.t("volume", "set"), qos=1)
        self._publish_discovery()
        client.publish(self.t("status"), "online", qos=1, retain=True)
        self._publish_state(force=True)

    def _on_disconnect(self, client, userdata, rc):
        log("disconnected, rc=", rc, "(auto-reconnect)")

    def _on_message(self, client, userdata, msg):
        payload = msg.payload.decode("utf-8", "replace").strip()
        log("rx", msg.topic, repr(payload))
        if msg.topic == self.t("volume", "set"):
            try:
                target = float(payload)
            except ValueError:
                log("ignoring bad volume payload:", repr(payload))
                return
            try:
                applied = set_volume(target)
            except Exception as e:  # noqa: BLE001
                log("set_volume failed:", repr(e))
                return
            log("volume ->", applied)
            self._publish_state(force=True)

    # --- publishing ---

    def _device(self):
        return {
            "identifiers": [self.node],
            "name": "MacBook Music Player",
            "model": "MacBook 2013",
            "manufacturer": "Apple",
        }

    def _publish_discovery(self):
        cfg = {
            "name": "Volume",
            "unique_id": self.node + "_volume",
            "object_id": self.node + "_volume",
            "command_topic": self.t("volume", "set"),
            "state_topic": self.t("volume"),
            "availability_topic": self.t("status"),
            "payload_available": "online",
            "payload_not_available": "offline",
            "min": 0,
            "max": 100,
            "step": 1,
            "mode": "slider",
            "icon": "mdi:volume-high",
            "device": self._device(),
        }
        topic = "%s/number/%s/volume/config" % (self.disc, self.node)
        self.c.publish(topic, json.dumps(cfg), qos=1, retain=True)
        log("published discovery:", topic)

    def _publish_state(self, force=False):
        vol = get_volume()
        if vol is None:
            return
        if force or vol != self.last_pub_vol:
            self.c.publish(self.t("volume"), str(vol), qos=1, retain=True)
            self.last_pub_vol = vol
            log("state volume=", vol)

    # --- loops ---

    def _poll_loop(self):
        while not self._stop.wait(self.poll):
            try:
                self._publish_state()
            except Exception as e:  # noqa: BLE001
                log("poll error:", repr(e))

    def run(self):
        host = self.cfg["broker_host"]
        port = int(self.cfg["broker_port"])
        log("connecting to %s:%d tls=%s" % (host, port, self.cfg.get("tls", True)))
        threading.Thread(target=self._poll_loop, daemon=True).start()
        while not self._stop.is_set():
            try:
                self.c.connect(host, port, keepalive=30)
                self.c.loop_forever(retry_first_connection=True)
            except Exception as e:  # noqa: BLE001
                log("connection loop crashed:", repr(e), "- retry in 5s")
                self._stop.wait(5)

    def shutdown(self, *_):
        log("shutting down")
        self._stop.set()
        try:
            self.c.publish(self.t("status"), "offline", qos=1, retain=True)
            self.c.disconnect()
        except Exception:  # noqa: BLE001
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(BASE_DIR, "config.json"))
    args = ap.parse_args()

    with open(args.config) as f:
        cfg = json.load(f)

    agent = Agent(cfg)
    signal.signal(signal.SIGTERM, agent.shutdown)
    signal.signal(signal.SIGINT, agent.shutdown)
    agent.run()


if __name__ == "__main__":
    main()
