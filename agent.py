"""Diger Agent on Fetch.ai / ASI:One (Agent Chat Protocol).

Two run modes:
1. Local + mailbox (this file, from the repo):
     pip install uagents
     AGENT_SEED="your-secret-seed" python agent.py
   Then register/connect it in Agentverse (Agents -> Launch an Agent ->
   Connect Agent -> Chat Protocol) so it is discoverable in ASI:One.
   The seed is a credential: keep it in .env, never commit it.

2. Agentverse hosted: paste the generated single file `hosted_agent.py`
   into the Agentverse Build tab (see README). Hosted agents get
   ASI1_BASE_URL / ASI1_API_KEY injected; set NEBIUS_API_KEY in the agent's
   environment/secrets to run the LLM on Nebius open models instead.

Hire it by chatting: send an Arabic data request, e.g.
  "اجمع لي قائمة بأكبر الجامعات في مصر مع المدينة وسنة التأسيس"
and it replies with a sourced table + CSV.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    TextContent,
    chat_protocol_spec,
)

from diger_agent.core import format_result, run_job
from diger_agent.llm import LLMError

SEED = os.environ.get("AGENT_SEED")
MAILBOX = os.environ.get("AGENT_MAILBOX", "true").lower() == "true"

agent = Agent(
    name="diger-agent",
    seed=SEED,
    port=int(os.environ.get("AGENT_PORT", "8000")),
    mailbox=MAILBOX,
)
protocol = Protocol(spec=chat_protocol_spec)


def text_chat(text: str, end_session: bool = False) -> ChatMessage:
    content = [TextContent(type="text", text=text)]
    if end_session:
        content.append(EndSessionContent(type="end-session"))
    return ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(), content=content)


@protocol.on_message(ChatMessage)
async def handle_message(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(
        sender,
        ChatAcknowledgement(
            timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id
        ),
    )
    request = (msg.text() or "").strip()
    if not request:
        await ctx.send(
            sender,
            text_chat(
                "أهلاً! أنا Diger Agent. ابعتلي طلب بيانات بالعربي، مثال: "
                "«اجمع لي قائمة بأكبر الجامعات في مصر مع المدينة وسنة التأسيس» "
                "وهجمعهولك من مصادر عامة في جدول موثّق بالمصادر."
            ),
        )
        return
    ctx.logger.info(f"Job hired: {request[:120]}")
    try:
        result = run_job(request)
        reply = format_result(result)
    except LLMError as e:
        reply = f"حصلت مشكلة في إعدادات النموذج: {e}"
    except Exception as e:  # never leave a hirer without an answer
        ctx.logger.exception("job failed")
        reply = f"حصلت مشكلة أثناء الجمع: {e}. جرّب طلباً أضيق أو أعد المحاولة."
    await ctx.send(sender, text_chat(reply, end_session=True))


@protocol.on_message(ChatAcknowledgement)
async def handle_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    ctx.logger.info(f"Ack from {sender}: {msg.acknowledged_msg_id}")


agent.include(protocol, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
