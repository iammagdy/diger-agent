import os, sys
import os as _o
for _k in list(_o.environ):
    if "proxy" in _k.lower(): _o.environ.pop(_k)
os.environ["DIGER_AGENT_LLM"] = "stub"
os.environ["AGENT_MAILBOX"] = "false"
os.environ["AGENT_SEED"] = "test-seed-local-only"
sys.path.insert(0, os.path.expanduser("~/workspace/diger-agent-shipmas"))

from datetime import datetime, timezone
from uuid import uuid4
from uagents import Agent, Bureau, Context, Protocol
from uagents_core.contrib.protocols.chat import chat_protocol_spec
from uagents_core.contrib.protocols.chat import ChatMessage, TextContent

import agent as diger  # the real agent module

client = Agent(name="hirer", seed="hirer-test-seed", port=8001)
proto = Protocol(spec=chat_protocol_spec)

@client.on_event("startup")
async def hire(ctx: Context):
    msg = ChatMessage(
        timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
        content=[TextContent(type="text", text="اجمع لي قائمة بأكبر الجامعات في مصر مع المدينة وسنة التأسيس")],
    )
    await ctx.send(diger.agent.address, msg)
    ctx.logger.info("Hire request sent")

@proto.on_message(ChatMessage)
async def got_reply(ctx: Context, sender: str, msg: ChatMessage):
    text = msg.text() or ""
    print("\n===== AGENT REPLY =====\n", text[:1500])
    print("===== END REPLY =====")
    os._exit(0 if "جامعة القاهرة" in text else 3)

from uagents_core.contrib.protocols.chat import ChatAcknowledgement
@proto.on_message(ChatAcknowledgement)
async def ack(ctx, sender, msg):
    pass
client.include(proto)
bureau = Bureau(port=8002)
bureau.add(diger.agent)
bureau.add(client)
bureau.run()
