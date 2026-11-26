"""
Fleet Device Registry
Manages persistent WebSocket connections, device status, and task routing for 1000+ phones.
"""

import time
import asyncio
import logging
from typing import Dict, Any, List, Optional
from fastapi import WebSocket

logger = logging.getLogger("FleetRegistry")

class DeviceConnection:
    def __init__(self, device_id: str, websocket: WebSocket, metadata: Dict[str, Any] = None):
        self.device_id = device_id
        self.websocket = websocket
        self.metadata = metadata or {}
        self.connected_at = time.time()
        self.last_heartbeat = time.time()
        self.status = "IDLE"  # IDLE, DOWNLOADING, POSTING, COMPLETED, ERROR
        self.tags = self.metadata.get("tags", ["default"])
        self.model = self.metadata.get("model", "Android Device")
        self.battery = self.metadata.get("battery", 100)
        self.ip_address = self.metadata.get("ip", "unknown")
        self.contacts = self.metadata.get("contacts", [])

    async def send_json(self, payload: Dict[str, Any]):
        await self.websocket.send_json(payload)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "device_id": self.device_id,
            "model": self.model,
            "battery": self.battery,
            "status": self.status,
            "ip_address": self.ip_address,
            "tags": self.tags,
            "contacts_count": len(self.contacts),
            "contacts": self.contacts[:20],
            "connected_duration_sec": int(time.time() - self.connected_at),
            "last_seen_sec_ago": int(time.time() - self.last_heartbeat)
        }

class DeviceRegistry:
    def __init__(self):
        self._devices: Dict[str, DeviceConnection] = {}
        self._lock = asyncio.Lock()

    async def register(self, device_id: str, websocket: WebSocket, metadata: Dict[str, Any]) -> DeviceConnection:
        async with self._lock:
            # If old connection exists, replace it cleanly
            if device_id in self._devices:
                logger.info(f"Device {device_id} reconnected, updating connection.")
            conn = DeviceConnection(device_id, websocket, metadata)
            self._devices[device_id] = conn
            logger.info(f"Registered device: {device_id} ({conn.model}). Total online: {len(self._devices)}")
            return conn

    async def unregister(self, device_id: str):
        async with self._lock:
            if device_id in self._devices:
                del self._devices[device_id]
                logger.info(f"Unregistered device: {device_id}. Remaining online: {len(self._devices)}")

    def get_device(self, device_id: str) -> Optional[DeviceConnection]:
        return self._devices.get(device_id)

    def list_all_devices(self) -> List[Dict[str, Any]]:
        return [dev.to_dict() for dev in self._devices.values()]

    def count(self) -> int:
        return len(self._devices)

    def update_heartbeat(self, device_id: str, battery: Optional[int] = None, status: Optional[str] = None):
        dev = self._devices.get(device_id)
        if dev:
            dev.last_heartbeat = time.time()
            if battery is not None:
                dev.battery = battery
            if status is not None:
                dev.status = status

    async def dispatch_task_to_device(self, device_id: str, task_payload: Dict[str, Any]) -> bool:
        dev = self._devices.get(device_id)
        if not dev:
            return False
        try:
            dev.status = "DISPATCHED"
            await dev.send_json(task_payload)
            return True
        except Exception as e:
            logger.error(f"Failed to send task to {device_id}: {e}")
            return False

    async def broadcast_task(self, task_payload: Dict[str, Any], tag: Optional[str] = None) -> Dict[str, bool]:
        """
        Dispatches job to all connected devices concurrently (supports 10,000+ devices).
        """
        targets = []
        for dev_id, dev in list(self._devices.items()):
            if tag and tag not in dev.tags:
                continue
            targets.append((dev_id, dev))

        if not targets:
            return {}

        results = {}

        async def _send_one(dev_id: str, dev: DeviceConnection):
            try:
                dev.status = "DISPATCHED"
                await dev.send_json(task_payload)
                return dev_id, True
            except Exception as e:
                logger.error(f"Broadcast error to {dev_id}: {e}")
                return dev_id, False

        # Run concurrent chunked broadcast for ultra-fast replication across 10,000+ phones
        batch_size = 500
        for i in range(0, len(targets), batch_size):
            chunk = targets[i:i + batch_size]
            batch_res = await asyncio.gather(*[_send_one(did, d) for did, d in chunk])
            for did, ok in batch_res:
                results[did] = ok

        return results
