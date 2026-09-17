"""Conversation APIs share one brand-scoped order-context representation."""
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.api.admin import conversations as api
from app.models import ConversationChannel, ConversationStatus
from app.services.customer_order_context import empty_order_context


def conversation(customer_id,brand_id):
    customer=NS(id=customer_id,phone="+919000000000",name="Example",instagram_username=None,
                profile_picture_url=None,lead_status=None,lead_score=0)
    return NS(id=uuid4(),customer_id=customer_id,brand_id=brand_id,channel_id=None,customer=customer,
              channel=ConversationChannel.WHATSAPP,status=ConversationStatus.WAITING,
              ai_handled=False,tags=[],assigned_to_id=None,assigned_at=None,
              started_at=datetime.now(timezone.utc),last_customer_message_at=None,
              last_agent_reply_at=None,last_ai_reply_at=None,needs_attention=True,
              ai_confidence_low=False,first_ad_id=None,first_ad_at=None)


class InboxOrderSerializationTests(unittest.IsolatedAsyncioTestCase):
    async def test_page_uses_one_context_batch_and_never_shares_between_brands(self):
        customer,cc,me=uuid4(),uuid4(),uuid4()
        first,other=conversation(customer,cc),conversation(customer,me)
        paid={**empty_order_context(),"total_orders":1,"purchased_orders":1}
        empty=empty_order_context()
        db=NS(execute=AsyncMock(return_value=NS(scalars=lambda:NS(all=lambda:[]))))
        with patch.object(api,"_batch_fetch_message_data",AsyncMock(return_value=({},{}))), \
             patch("app.services.customer_order_context.batch_order_context",AsyncMock(
                 return_value={(customer,cc):paid,(customer,me):empty})) as context:
            rows=await api._format_conversations(db,[first,other])
        context.assert_awaited_once_with(db,[(customer,cc),(customer,me)])
        self.assertEqual(rows[0]["order_context"]["purchased_orders"],1)
        self.assertEqual(rows[1]["order_context"]["total_orders"],0)

    async def test_detail_reuses_full_list_representation_for_deep_link(self):
        conv=conversation(uuid4(),uuid4())
        db=NS(execute=AsyncMock(return_value=NS(scalar_one_or_none=lambda:conv)))
        row={"id":str(conv.id),"brand":{"id":str(conv.brand_id)},"order_context":empty_order_context()}
        with patch.object(api,"_format_conversations",AsyncMock(return_value=[row])) as formatter:
            result=await api.get_conversation(str(conv.id),db=db,current_agent=None)
        formatter.assert_awaited_once_with(db,[conv])
        self.assertEqual(result,row)


if __name__=="__main__":unittest.main()
