"""
Fleet Device Registry
Manages persistent WebSocket connections, device status, and task routing for 1000+ phones.
"""

import os
import json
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
        self.accessibility_active = bool(self.metadata.get("accessibility_active", False))
        self.has_whatsapp = bool(self.metadata.get("has_whatsapp", True))
        self.has_instagram = bool(self.metadata.get("has_instagram", False))
        self.whatsapp_pkg = str(self.metadata.get("whatsapp_pkg", "com.whatsapp"))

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
            "accessibility_active": self.accessibility_active,
            "has_whatsapp": self.has_whatsapp,
            "has_instagram": self.has_instagram,
            "whatsapp_pkg": self.whatsapp_pkg,
            "contacts_count": len(self.contacts),
            "contacts": self.contacts[:20],
            "connected_duration_sec": int(time.time() - self.connected_at),
            "last_seen_sec_ago": int(time.time() - self.last_heartbeat)
        }

class DeviceRegistry:
    def __init__(self, state_file: Optional[str] = None):
        self._devices: Dict[str, DeviceConnection] = {}
        self._lock = asyncio.Lock()
        self._state_file = state_file or os.path.join("data", "device_pending_queue.json")
        self._pending_tasks: Dict[str, List[Dict[str, Any]]] = {}
        self._known_devices: Dict[str, Dict[str, Any]] = {}
        self._load_state()

    def _load_state(self):
        try:
            if os.path.exists(self._state_file):
                with open(self._state_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._pending_tasks = data.get("pending_tasks", {}) or {}
                self._known_devices = data.get("known_devices", {}) or {}
        except Exception as e:
            logger.warning(f"Could not load offline queue state: {e}")

    def _save_state(self):
        try:
            parent = os.path.dirname(self._state_file)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(self._state_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "pending_tasks": self._pending_tasks,
                        "known_devices": self._known_devices,
                    },
                    f,
                    indent=2,
                )
        except Exception as e:
            logger.warning(f"Could not save offline queue state: {e}")

    async def register(self, device_id: str, websocket: WebSocket, metadata: Dict[str, Any]) -> DeviceConnection:
        async with self._lock:
            if device_id in self._devices:
                logger.info(f"Device {device_id} reconnected, updating connection.")
            conn = DeviceConnection(device_id, websocket, metadata)
            self._devices[device_id] = conn
            self._known_devices[device_id] = {
                "model": conn.model,
                "tags": conn.tags,
                "last_connected_at": time.time(),
            }
            self._save_state()
            logger.info(f"Registered device: {device_id} ({conn.model}). Total online: {len(self._devices)}")
            return conn

    async def unregister(self, device_id: str, websocket: Optional[WebSocket] = None):
        async with self._lock:
            existing = self._devices.get(device_id)
            if existing is not None and (websocket is None or existing.websocket is websocket):
                del self._devices[device_id]
                logger.info(f"Unregistered device: {device_id}. Remaining online: {len(self._devices)}")

    async def enqueue_offline_task(self, device_id: str, task_payload: Dict[str, Any]) -> int:
        async with self._lock:
            q = self._pending_tasks.setdefault(device_id, [])
            task_id = task_payload.get("task_id")
            if not task_id or not any(item.get("task_id") == task_id for item in q):
                item = dict(task_payload)
                item["_queued_at"] = time.time()
                q.append(item)
                self._save_state()
            return len(q)

    async def flush_offline_tasks(self, device_id: str) -> int:
        async with self._lock:
            dev = self._devices.get(device_id)
            queued = list(self._pending_tasks.get(device_id, []))
            if not dev or not queued:
                return 0
            remaining: List[Dict[str, Any]] = []
            delivered = 0
            for idx, item in enumerate(queued):
                payload = {k: v for k, v in item.items() if not k.startswith("_")}
                try:
                    dev.status = "DISPATCHED"
                    await dev.send_json(payload)
                    delivered += 1
                except Exception as e:
                    logger.warning(f"Failed replaying offline task to {device_id}: {e}")
                    remaining.extend(queued[idx:])
                    break
            if remaining:
                self._pending_tasks[device_id] = remaining
            else:
                self._pending_tasks.pop(device_id, None)
            self._save_state()
            return delivered

    def get_pending_queue_counts(self) -> Dict[str, int]:
        return {k: len(v) for k, v in self._pending_tasks.items() if v}

    def is_known_device(self, device_id: str) -> bool:
        return device_id in self._devices or device_id in self._known_devices

    def get_device(self, device_id: str) -> Optional[DeviceConnection]:
        return self._devices.get(device_id)

    def list_all_devices(self) -> List[Dict[str, Any]]:
        return [dev.to_dict() for dev in self._devices.values()]

    def count(self) -> int:
        return len(self._devices)

    def update_heartbeat(
        self,
        device_id: str,
        battery: Optional[int] = None,
        status: Optional[str] = None,
        accessibility_active: Optional[bool] = None,
        has_whatsapp: Optional[bool] = None,
        has_instagram: Optional[bool] = None
    ):
        dev = self._devices.get(device_id)
        if dev:
            dev.last_heartbeat = time.time()
            if battery is not None:
                dev.battery = battery
            if status is not None:
                dev.status = status
            if accessibility_active is not None:
                dev.accessibility_active = accessibility_active
            if has_whatsapp is not None:
                dev.has_whatsapp = has_whatsapp
            if has_instagram is not None:
                dev.has_instagram = has_instagram

    async def dispatch_task_to_device(
        self,
        device_id: str,
        task_payload: Dict[str, Any],
        queue_if_offline: bool = True,
    ) -> bool:
        dev = self._devices.get(device_id)
        if not dev:
            if queue_if_offline and device_id != "all":
                await self.enqueue_offline_task(device_id, task_payload)
                logger.info(f"Device {device_id} currently offline; held task {task_payload.get('task_id')} for reconnect replay.")
                return True
            return False
        try:
            dev.status = "DISPATCHED"
            await dev.send_json(task_payload)
            return True
        except Exception as e:
            logger.error(f"Failed to send task to {device_id}: {e}")
            if queue_if_offline:
                await self.enqueue_offline_task(device_id, task_payload)
                return True
            return False

    async def send_to_device(self, device_id: str, payload: Dict[str, Any]) -> bool:
        dev = self._devices.get(device_id)
        if not dev:
            return False
        try:
            await dev.send_json(payload)
            return True
        except Exception as e:
            logger.error(f"Failed to send message to {device_id}: {e}")
            return False

    async def broadcast_task(self, task_payload: Dict[str, Any], tag: Optional[str] = None) -> Dict[str, bool]:
        """
        Dispatches job to all connected devices concurrently AND queues for known offline devices.
        """
        targets = []
        for dev_id, dev in list(self._devices.items()):
            if tag and tag not in dev.tags:
                continue
            targets.append((dev_id, dev))

        offline_targets = []
        for dev_id, meta in list(self._known_devices.items()):
            if dev_id in self._devices:
                continue
            dev_tags = meta.get("tags", ["default"])
            if tag and tag not in dev_tags:
                continue
            offline_targets.append(dev_id)

        results: Dict[str, bool] = {}

        async def _send_one(dev_id: str, dev: DeviceConnection):
            try:
                dev.status = "DISPATCHED"
                await dev.send_json(task_payload)
                return dev_id, True
            except Exception as e:
                logger.error(f"Broadcast error to {dev_id}: {e}")
                await self.enqueue_offline_task(dev_id, task_payload)
                return dev_id, True

        # Run concurrent chunked broadcast for ultra-fast replication across 10,000+ phones
        batch_size = 500
        for i in range(0, len(targets), batch_size):
            chunk = targets[i:i + batch_size]
            batch_res = await asyncio.gather(*[_send_one(did, d) for did, d in chunk])
            for did, ok in batch_res:
                results[did] = ok

        for off_id in offline_targets:
            await self.enqueue_offline_task(off_id, task_payload)
            results[off_id] = True

        return results
