"""
Cross-worker WebSocket fan-out correctness proof for the Redis backplane.

Simulates TWO workers in one process: two independent WebSocketManager instances
that share state ONLY via Redis pub/sub — exactly like two real uvicorn workers.
Fake websockets record what they receive. Asserts the core invariant:

  * cross-worker delivery: a message published by worker A reaches a subscriber
    whose socket lives on worker B (only possible via the backplane);
  * exactly-once / no double-send: a connection that is BOTH a conversation
    subscriber (L1) AND the assigned agent (L2) receives each message ONCE
    (proves the shared delivery_id de-dupe).

Run inside the backend image against an ISOLATED Redis (throwaway container):
  docker run --rm --network carboncraft_network -v /opt/carboncraft/loadtest:/loadtest -w /app \
    -e ENVIRONMENT=development -e WS_BACKPLANE_ENABLED=true \
    -e REDIS_URL=redis://cc_lt_redis:6379/0 -e SECRET_KEY=loadtest_dummy_secret_key_32_chars_min \
    -e DATABASE_URL=postgresql+asyncpg://x:x@localhost/x \
    carboncraft-backend python /loadtest/backplane_proof.py
"""
import asyncio
from uuid import uuid4

from app.websocket.manager import WebSocketManager, ConnectionInfo
from app.websocket.events import NewMessageEvent, ConversationListUpdateEvent


class FakeWS:
    def __init__(self):
        self.sent = []

    async def accept(self):
        pass

    async def send_json(self, data):
        self.sent.append(data)


async def add_conn(mgr, agent_id, conv):
    ws = FakeWS()
    cid = str(uuid4())
    mgr._connections[cid] = ConnectionInfo(ws, agent_id, "t", cid)
    mgr._agent_connections.setdefault(agent_id, set()).add(cid)
    await mgr.subscribe_to_conversation(cid, conv)
    return ws


def count_new(ws):
    return sum(1 for m in ws.sent if m.get("type") == "new_message")


async def fire(mgr, conv, n, assigned):
    for i in range(n):
        full = NewMessageEvent.create(
            message_id=str(uuid4()), conversation_id=str(conv), customer_id=str(uuid4()),
            content=f"m{i}", message_type="text", direction="inbound", sender_name="t",
        )
        lst = ConversationListUpdateEvent.create(
            conversation_id=str(conv), last_message_preview=f"m{i}", last_message_at="now",
            direction="inbound", sender_name="t",
        )
        await mgr.broadcast_new_message(conv, full, lst, assigned_agent_id=assigned)


async def main():
    conv = uuid4()
    agentA = uuid4()
    agentB = uuid4()

    mgrA = WebSocketManager()
    mgrB = WebSocketManager()
    await mgrA.start_backplane()
    await mgrB.start_backplane()
    assert mgrA._bp_active() and mgrB._bp_active(), "backplane not active (WS_BACKPLANE_ENABLED / Redis?)"

    # agentA's socket lives on worker A and is subscribed to conv (will ALSO be the
    # assigned agent -> exercises L1+L2 dedup). agentB's socket lives on worker B,
    # subscribed to conv -> exercises cross-worker delivery.
    wsA = await add_conn(mgrA, agentA, conv)
    wsB = await add_conn(mgrB, agentB, conv)
    await asyncio.sleep(0.6)  # let both subscriber loops settle

    M = 25
    await fire(mgrA, conv, M, assigned=agentA)   # publish from A, assigned = subscriber on A
    await fire(mgrB, conv, M, assigned=agentB)   # publish from B, assigned = subscriber on B
    await asyncio.sleep(1.2)  # let fan-out settle

    a = count_new(wsA)
    b = count_new(wsB)
    expected = 2 * M
    print(f"agentA conn (subscriber + sometimes-assigned, worker A): {a} new_message (expect {expected})")
    print(f"agentB conn (subscriber + sometimes-assigned, worker B): {b} new_message (expect {expected})")
    ok = (a == expected and b == expected)
    print("RESULT:", "PASS — exactly-once cross-worker fan-out" if ok else "FAIL — dupes or misses")

    await mgrA.stop_backplane()
    await mgrB.stop_backplane()
    raise SystemExit(0 if ok else 1)


asyncio.run(main())
