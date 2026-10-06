import asyncio
import importlib.util
import json
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4
from starlette.requests import Request

from app.services import remora_print_bridge as relay
from app.api import bridge as api

class Response:
 def __init__(self,data=None,content=b'%PDF-test'):self.data=data;self.content=content
 def json(self):return self.data

def request(token='test-token'):
 return Request({'type':'http','headers':[(b'x-api-key',token.encode())]})

class RelayTest(unittest.IsolatedAsyncioTestCase):
 async def test_prefixed_job_routes_pdf_and_ack(self):
  jid=str(uuid4())
  with patch.object(relay,'request_remora',AsyncMock(return_value=Response({'ok':True}))) as remote:
   pdf=await relay.forward('remora-'+jid,'label.pdf');self.assertEqual(pdf.body,b'%PDF-test')
   ack=await relay.forward('remora-'+jid,'ack',{'status':'printed'});self.assertEqual(ack.status_code,200)
   remote.assert_awaited_with('jobs/'+jid+'/ack',{'status':'printed'})
   bad=await relay.forward('remora-../../secret','label.pdf');self.assertEqual(bad.status_code,400)
 async def test_poll_preserves_remora_namespace(self):
  job={'id':'remora-'+str(uuid4()),'shipment_id':'remora-cuid','status':'claimed'}
  with patch.object(relay,'request_remora',AsyncMock(return_value=Response({'job':job}))):
   result=await relay.poll('office');self.assertEqual(json.loads(result.body)['job'],job)
 async def test_failure_does_not_break_carbon_queue(self):
  with patch.object(relay,'request_remora',AsyncMock(side_effect=TimeoutError)):
   self.assertIsNone(await relay.poll('office'));await relay.heartbeat('office')
   self.assertEqual((await relay.forward('remora-'+str(uuid4()),'label.pdf')).status_code,502)
 async def test_bridge_auth_applies_before_relay(self):
  with patch.object(api.settings,'print_bridge_token','test-token'),patch.object(relay,'forward',AsyncMock()) as forward:
   response=await api.get_label_pdf('remora-'+str(uuid4()),request('wrong'),None)
   self.assertEqual(response.status_code,401);forward.assert_not_awaited()
 async def test_carbon_jobs_take_priority_and_empty_queue_relays(self):
  service=AsyncMock();service.claim_next_job.return_value=None
  with patch.object(api.settings,'print_bridge_token','test-token'),patch.object(api,'PrintJobService',return_value=service),patch.object(relay,'heartbeat',AsyncMock()),patch.object(relay,'poll',AsyncMock(return_value=api.JSONResponse({'job':{'id':'remora-test'}}))) as external:
   response=await api.poll(request(),'office',None);self.assertEqual(json.loads(response.body)['job']['id'],'remora-test')
   service.claim_next_job.return_value=object()
   with patch.object(api.PrintJobResponse,'model_validate',return_value=None):
    await api.poll(request(),'office',None)
   self.assertEqual(external.await_count,1)

if __name__ == '__main__':
 unittest.main()
