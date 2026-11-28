"""AP menu companion: observer by default; optional isolated native chest pilot."""
import asyncio
import json
from collections import deque
from urllib.parse import urlsplit

from .registry import GAME


def server_url(value):
    value = value.strip()
    if "://" not in value:
        value = "ws://" + value
    url = urlsplit(value)
    if (url.scheme not in ("ws", "wss") or not url.hostname or url.username is not None
            or url.password is not None or url.query or url.fragment):
        raise ValueError("Use a server hostname or IP and port, without credentials in the address")
    if url.port is None:
        raise ValueError("Include the server port, for example localhost:38281")
    if not 1 <= url.port <= 65535:
        raise ValueError("Invalid server port")
    return value


class PanelSession:
    def __init__(self, request, report, log=None, pilot=None, notify=None):
        self.url = server_url(request["server"])
        self.slot = request["slot"].strip()
        if not self.slot:
            raise ValueError("Enter the slot name from your YAML")
        self.password = request.get("password") or None
        self.death_link = bool(request.get("death_link"))
        self.report, self.log = report, log
        self.pilot = pilot
        from .deathlink import DeathLink
        self.deaths = (DeathLink(pilot, self.slot) if self.death_link and request.get('death_protocol') == 1
                       and getattr(pilot, 'supports_deathlink', False) else None)
        self.notify = notify
        self.monitor_task = None
        self.ws = None
        self.authenticated = False
        self.players, self.games, self.names = {}, {}, {}
        self.team, self.slot_id = 0, 0
        self.seen_items = set()
        self.room_seed = None
        self.pending_items = deque(maxlen=200)

    async def emit(self, text):
        text = str(text)
        if self.password:
            text = text.replace(self.password, "[redacted]")
        # Split multiline help into bounded log rows instead of silently truncating commands.
        for line in text.splitlines()[:200] or [""]:
            clean = "".join(c if 32 <= ord(c) < 127 else " " for c in line)
            for at in range(0, min(len(clean), 768 * 16) or 1, 768):
                if self.log:
                    await self.log(clean[at:at + 768])

    def player(self, value):
        try:
            return self.players.get(int(value), "Player " + str(value))
        except (TypeError, ValueError):
            return "Unknown player"

    def named(self, kind, value, player):
        try:
            game = self.games.get(int(player), GAME)
            return self.names.get(game, {}).get(kind, {}).get(int(value), f"{kind.title()} #{value}")
        except (TypeError, ValueError):
            return f"Unknown {kind}"

    def update_players(self, packet):
        for entry in packet.get("players", []):
            if isinstance(entry, dict):
                team, slot, alias = entry.get("team"), entry.get("slot"), entry.get("alias")
            else:
                team, slot, alias = entry[:3]
            if team == self.team:
                self.players[int(slot)] = str(alias)
        for slot, info in packet.get("slot_info", {}).items():
            self.games[int(slot)] = info.get("game", GAME)
            self.players.setdefault(int(slot), info.get("name", f"Player {slot}"))

    def render_json(self, parts):
        result = []
        for part in parts[:256]:
            text, kind = str(part.get("text", "")), part.get("type", "text")
            if kind == "player_id":
                text = self.player(text)
            elif kind in ("item_id", "location_id"):
                text = self.named(kind.split("_")[0], text, part.get("player", self.slot_id))
            result.append(text)
        return "".join(result)

    async def send_command(self, text):
        if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > 255 or any(ord(c) < 32 for c in text):
            await self.emit("Command rejected: enter 1-255 characters on one line.")
            return False
        if not self.authenticated or self.ws is None:
            await self.emit("Command not sent: wait until connected.")
            return False
        if self.pilot and hasattr(self.pilot, 'command') and await self.pilot.command(text, self.emit):
            return True
        try:
            await self.ws.send(json.dumps([{"cmd": "Say", "text": text}]))
        except Exception:
            # Never retry a potentially charged hint automatically.
            await self.emit("Command delivery uncertain after disconnection; it will not be retried automatically.")
            return False
        await self.emit("> " + text)
        return True

    async def packet(self, packet, ws):
        cmd = packet.get("cmd")
        if cmd == "RoomInfo":
            seed = packet.get("seed_name")
            if self.room_seed != seed:
                self.seen_items.clear()
                self.pending_items.clear()
                self.room_seed = seed
            await ws.send(json.dumps([{
                "cmd": "Connect", "game": self.pilot.plan["game"] if self.pilot else GAME, "name": self.slot,
                "password": self.password, "uuid": "longshot-ap-panel-" + self.slot,
                "version": {"major": 0, "minor": 6, "build": 7, "class": "Version"},
                "tags": (["AP", "DeathLink"] if self.deaths else ["AP"] if self.pilot else ["AP", "Tracker"]), "items_handling": getattr(self.pilot, 'items_handling', 0) if self.pilot else 7, "slot_data": True,
            }]))
        elif cmd == "Connected":
            self.authenticated = True
            self.team, self.slot_id = packet.get("team", 0), packet.get("slot", 0)
            self.update_players(packet)
            if self.pilot and hasattr(self.pilot, 'receive'): self.pilot.player_name = self.player
            await ws.send(json.dumps([{"cmd": "GetDataPackage", "games": sorted(set(self.games.values()) | {self.pilot.plan["game"] if self.pilot else GAME})}]))
            if self.pilot:
                await ws.send(json.dumps([self.pilot.authenticate(packet, self.room_seed)]))
                await self.report("Connected. Verifying the prepared placements...")
            else:
                suffix = " DeathLink inactive: game hooks unavailable." if self.death_link else ""
                await self.report("Connected (read-only). Native randomization unavailable." + suffix)
                await self.emit("Connected. Commands: !help, !hint Item Name. Item messages do not grant items in this build.")
        elif cmd == "LocationInfo" and self.pilot:
            self.pilot.placement(packet)
            await self.report("Connected.")
            await self.emit(getattr(self.pilot,'ready_message',
                "Prepared seed verified. Check scanning waits for gameplay; the AP connection stays active in menus."))
            if self.deaths:
                await self.emit("DeathLink enabled for the bound save.")
            elif self.death_link:
                await self.emit("DeathLink unavailable with this runtime or profile.")
            if not self.monitor_task:
                self.monitor_task = asyncio.create_task(self.monitor(ws))
        elif cmd == "ConnectionRefused":
            reason = "Wrong room password." if "InvalidPassword" in packet.get("errors", []) else "Check slot name and game."
            await self.report("Connection refused. " + reason)
            return False
        elif cmd == "Bounced" and self.deaths and self.authenticated:
            self.deaths.receive(packet)
        elif cmd == "RoomUpdate":
            self.update_players(packet)
            if self.pilot:
                checked = packet.get("checked_locations", [])
                self.pilot.acknowledge(checked)
                if checked:
                    await self.emit(self.pilot.acknowledgement_text(checked) if hasattr(self.pilot, 'acknowledgement_text')
                                    else "Server acknowledged: KF Kokiri Sword Chest.")
        elif cmd == "DataPackage":
            for game, data in packet.get("data", {}).get("games", {}).items():
                self.names[game] = {kind: {int(value): name for name, value in data.get(kind + "_name_to_id", {}).items()}
                                    for kind in ("item", "location")}
            await self.flush_items()
        elif cmd == "Print":
            await self.emit(packet.get("text", ""))
        elif cmd == "PrintJSON":
            await self.emit(self.render_json(packet.get("data", [])))
        elif cmd == "ReceivedItems":
            if self.pilot and hasattr(self.pilot, 'receive'):
                async def send(packet): await ws.send(json.dumps([packet]))
                await self.pilot.receive(packet, send, self.emit)
                return True
            start = packet.get("index", 0)
            for offset, item in enumerate(packet.get("items", [])):
                index = start + offset
                if index in self.seen_items:
                    continue
                self.seen_items.add(index)
                if isinstance(item, dict):
                    value, sender = item.get("item"), item.get("player")
                else:
                    value, sender = item[0], item[2]
                self.pending_items.append((index, value, sender))
            await self.flush_items()
        return True

    async def flush_items(self):
        if self.games.get(self.slot_id, GAME) not in self.names:
            return # DataPackage follows Connected; retain a bounded history until names arrive.
        while self.pending_items:
            index, value, sender = self.pending_items.popleft()
            await self.emit(f"Server item #{index + 1}: {self.named('item', value, self.slot_id)} from {self.player(sender)} (not applied to game)")

    async def monitor(self, ws):
        async def send(packet): await ws.send(json.dumps([packet]))
        try:
            while True:
                await self.pilot.tick(send, self.emit)
                await self.flush_notifications()
                if self.deaths:
                    await self.deaths.tick(send, self.emit)
                await asyncio.sleep(.25)
        except Exception:
            await self.report("Check reporting stopped. Preserve the save and journal; inspect the bridge/build/placement error before retrying.")
            await ws.close()

    async def flush_notifications(self):
        queue = getattr(self.pilot, 'notifications', None)
        if queue is None:
            return
        for event in queue.drain():
            if self.notify:
                try:
                    # Cosmetic bridge failures must never retry grants or stop AP.
                    clean = {k: (v.replace(self.password, '[redacted]') if self.password else v)[:160 if k == 'key' else 128]
                             if isinstance(v, str) else v for k, v in event.items()}
                    await self.notify(clean)
                except Exception:
                    self.notify = None
                    try:
                        await self.emit('Pickup HUD unavailable; confirmed rewards remain in the AP log.')
                    except Exception:
                        pass

    async def run(self):
        from websockets.asyncio.client import connect
        from websockets.exceptions import ConnectionClosed
        delay = 0.25
        try:
            while True:
                try:
                    await self.report("Connecting...")
                    async with connect(self.url, max_size=8 << 20, open_timeout=10) as ws:
                        self.ws = ws
                        delay = 0.25
                        async for raw in ws:
                            packets = json.loads(raw)
                            if not isinstance(packets, list):
                                raise ValueError("Invalid server packet")
                            for packet in packets:
                                if not await self.packet(packet, ws):
                                    return
                        await self.report("Disconnected; reconnecting...")
                except (ConnectionClosed, OSError, asyncio.TimeoutError):
                    await self.report("Connection lost; retrying. Disconnect to stop.")
                finally:
                    if self.monitor_task:
                        self.monitor_task.cancel()
                        await asyncio.gather(self.monitor_task, return_exceptions=True)
                        self.monitor_task = None
                    if self.pilot: self.pilot.validated = False
                    if self.deaths:
                        self.deaths.reset()
                    self.authenticated = False
                    self.ws = None
                await asyncio.sleep(delay)
                delay = min(10, delay * 2)
        finally:
            self.password = None


async def serve_panel(game, stopped, pilot=None):
    task = session = None
    active_serial = None
    try:
        while not stopped():
            request = await game.call("ap_panel_poll")
            action = request.get("action", 0)
            if action == 3:
                if session and task and not task.done() and request.get("serial") == active_serial:
                    await session.send_command(request.get("message", ""))
                elif request.get("serial") == active_serial:
                    await game.call("ap_panel_log", serial=active_serial, text="Command not sent: connect first.")
            elif action in (1, 2):
                if task:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    task = None
                session = None
                active_serial = request["serial"]

                async def report(text, serial=active_serial):
                    await game.call("ap_panel_status", serial=serial, text=text[:240])

                async def log(text, serial=active_serial):
                    await game.call("ap_panel_log", serial=serial, text=text[:768])

                async def notify(event, serial=active_serial):
                    reply = await game.call('ap_panel_notify', serial=serial, reply_timeout=1.0, **event)
                    if not reply.get('ok'):
                        raise RuntimeError('Pickup HUD unavailable')

                if action == 2:
                    await report("Disconnected.")
                else:
                    try:
                        session = PanelSession(request, report, log, pilot=pilot, notify=notify) if pilot else PanelSession(request, report, log)
                    except ValueError:
                        await report("Enter a valid hostname/IP:port and slot name.")
                    else:
                        task = asyncio.create_task(session.run())
                    request.pop("password", None)
            if task and task.done():
                try:
                    task.result()
                except Exception:
                    await report("Connection stopped. Check server address and try Connect again.")
                task = session = None
            await asyncio.sleep(0.1)
    except Exception as error:
        if getattr(error, "code", None) != 2 and not isinstance(error, (ConnectionError, OSError)):
            raise
        # The game closes the pipe before its process handle becomes signalled.
        # Wait briefly for normal shutdown; never retry writes or kill the game.
        for _ in range(10):
            if stopped():
                print("Longshot closed; AP companion stopped.")
                return
            await asyncio.sleep(.1)
        print("AP companion stopped: local connection lost while Longshot is still running. "
              "The game was left open; save and restart it with the AP launcher.")
        return
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
