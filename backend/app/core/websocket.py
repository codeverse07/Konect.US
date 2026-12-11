from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Set
from fastapi import WebSocket


class ConnectionManager:
    """Manages active WebSocket connections per user and per room for real-time messaging, presence, typing, and notifications."""

    def __init__(self):
        self.user_connections: Dict[str, Set[WebSocket]] = defaultdict(set)
        self.room_connections: Dict[str, Set[WebSocket]] = defaultdict(set)
        self.ws_to_user: Dict[WebSocket, str] = {}
        self.ws_rooms: Dict[WebSocket, Set[str]] = defaultdict(set)

    async def connect(self, websocket: WebSocket, user_id: str) -> None:
        await websocket.accept()
        self.user_connections[user_id].add(websocket)
        self.ws_to_user[websocket] = user_id
        await self.broadcast_presence(user_id, online=True)

    def disconnect(self, websocket: WebSocket) -> str | None:
        user_id = self.ws_to_user.pop(websocket, None)
        if user_id:
            self.user_connections[user_id].discard(websocket)
            if not self.user_connections[user_id]:
                self.user_connections.pop(user_id, None)
        rooms = self.ws_rooms.pop(websocket, set())
        for room_id in rooms:
            self.room_connections[room_id].discard(websocket)
            if not self.room_connections[room_id]:
                self.room_connections.pop(room_id, None)
        return user_id

    def join_room(self, websocket: WebSocket, room_id: str) -> None:
        self.room_connections[room_id].add(websocket)
        self.ws_rooms[websocket].add(room_id)

    def leave_room(self, websocket: WebSocket, room_id: str) -> None:
        self.room_connections[room_id].discard(websocket)
        self.ws_rooms[websocket].discard(room_id)

    def ensure_user_joined_room(self, user_id: str, room_id: str) -> None:
        for ws in list(self.user_connections.get(user_id, set())):
            self.join_room(ws, room_id)

    def is_user_online(self, user_id: str) -> bool:
        return bool(self.user_connections.get(user_id))

    def get_online_user_ids(self) -> List[str]:
        return list(self.user_connections.keys())

    async def send_to_user(self, user_id: str, event: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws in list(self.user_connections.get(user_id, set())):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    async def broadcast_to_room(
        self, room_id: str, event: Dict[str, Any], exclude_user_id: str | None = None
    ) -> None:
        dead: List[WebSocket] = []
        for ws in list(self.room_connections.get(room_id, set())):
            uid = self.ws_to_user.get(ws)
            if exclude_user_id and uid == exclude_user_id:
                continue
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    async def broadcast_presence(self, user_id: str, online: bool) -> None:
        event = {
            "type": "presence",
            "user_id": user_id,
            "online": online,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        # Notify rooms where this user is connected
        notified: Set[WebSocket] = set()
        for ws in list(self.user_connections.get(user_id, set())):
            for room_id in self.ws_rooms.get(ws, set()):
                for peer_ws in list(self.room_connections.get(room_id, set())):
                    if peer_ws not in notified:
                        notified.add(peer_ws)
                        try:
                            await peer_ws.send_json(event)
                        except Exception:
                            pass


ws_manager = ConnectionManager()
