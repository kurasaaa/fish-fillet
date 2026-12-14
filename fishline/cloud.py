"""Publish the live machine state to HiveMQ Cloud over MQTT (TLS) for the web dashboard.

Outgoing only: nothing received from the cloud can reach the machine, and a lost internet
connection never affects the line. The password comes from FISHLINE_HIVEMQ_PASSWORD, never
from a file in this repository.
"""
import json
import os
import threading


def make_client():
    import paho.mqtt.client as mqtt
    return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fishline-v2-{os.getpid()}")


class CloudPublisher:
    def __init__(self, cfg, snapshot, client_factory=make_client):
        self.cfg, self.snapshot, self.factory = cfg, snapshot, client_factory
        self.client = None
        self._stop = threading.Event()

    def start(self):
        if not self.cfg["enabled"]:
            return False
        user, password = os.environ.get("FISHLINE_HIVEMQ_USERNAME"), os.environ.get("FISHLINE_HIVEMQ_PASSWORD")
        if not user or not password:
            print("[cloud] FISHLINE_HIVEMQ_USERNAME/PASSWORD not set: not publishing to HiveMQ Cloud")
            return False
        try:
            self.client = self.factory()
            self.client.username_pw_set(user, password)
            self.client.tls_set()
            self.client.connect_async(self.cfg["host"], self.cfg["port"])
            self.client.loop_start()
        except Exception as e:
            print(f"[cloud] cannot start MQTT: {type(e).__name__}: {e}")
            self.client = None
            return False
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def publish_once(self):
        try:
            self.client.publish(self.cfg["topic"], json.dumps(self.snapshot(), default=str), qos=0, retain=True)
        except Exception as e:      # the cloud must never stop the line
            print(f"[cloud] publish failed: {type(e).__name__}: {e}")

    def _run(self):
        while not self._stop.wait(self.cfg["publish_ms"] / 1000):
            self.publish_once()

    def stop(self):
        self._stop.set()
        if self.client:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:
                pass
