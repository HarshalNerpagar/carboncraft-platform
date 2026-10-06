"""Read-only PostgreSQL fixture checks for commercial first-paid evidence.

Set CARBONCRAFT_GROWTH_SQL_TESTS=1 on the VPS to execute fixture-only CTEs. No
application startup, table creation, customer rows, credentials or writes.
"""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import unittest
from datetime import datetime

SPEC = importlib.util.spec_from_file_location(
    "growth_measurement", Path(__file__).parents[1] / "app/services/growth_measurement.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
START = datetime.fromisoformat("2026-09-14T00:00:00+00:00")
END = datetime.fromisoformat("2026-09-15T00:00:00+00:00")


def fixture_order(**changes):
    o = dict(id="o1",brand_id="b1",customer_id="c1",conversation_id="conv1",order_number="TEST-1",
             created_at="2026-09-14T01:00:00Z",source="website",amount=2999,currency="INR",market="IN",
             advance_amount=1000,advance_paid=1000,balance_paid=0,
             status="confirmed",payment_status="advance_paid",service_type="diy",
             card_type="matte_black",razorpay_order_id="rp1",verified_by_agent_id=None,
             awaiting_payment_verification=False,acquisition={"experiment":"D02",
               "arm":"prospecting","campaign_id":"100","adset_id":"200","ad_id":"300",
               "utm_content":"ace-control","provenance":"website_click",
               "first_touch_at":"2026-09-14T01:30:00Z"})
    o.update(changes)
    return o


def fixture_payment(**changes):
    p=dict(id="p1",order_id="o1",brand_id="b1",amount=1000,currency="INR",
           upi_id=None,bank_reference=None,error_code=None,
           payment_type="advance",status="success",created_at="2026-09-14T02:00:00Z",
           verified_at="2026-09-14T02:00:00Z",verified_amount=1000,refunded_at=None,
           razorpay_payment_id="pay1",razorpay_order_id="rp1",
           gateway_response={"status":"captured","currency":"INR","amount":100000,
                             "order_id":"rp1","id":"pay1"})
    p.update(changes)
    return p


SCHEMAS={
 "brands":"id text, slug text",
 "agents":"id text, role text",
 "customer_pilot_staff_entries":"id text,session_id text,result jsonb",
 "customer_pilot_sessions":"id text,conversation_id text",
 "orders":"id text,brand_id text,customer_id text,conversation_id text,order_number text,created_at timestamptz,source text,amount numeric,currency text,market text,advance_amount numeric,advance_paid numeric,balance_paid numeric,status text,payment_status text,service_type text,card_type text,razorpay_order_id text,verified_by_agent_id text,awaiting_payment_verification boolean,acquisition jsonb",
 "payments":"id text,order_id text,brand_id text,upi_id text,bank_reference text,error_code text,amount numeric,currency text,payment_type text,status text,created_at timestamptz,verified_at timestamptz,verified_amount numeric,refunded_at timestamptz,razorpay_payment_id text,razorpay_order_id text,gateway_response jsonb",
 "ad_referrals":"conversation_id text,customer_id text,brand_id text,received_at timestamptz,channel text,source_type text,source_id text,ad_slug text",
 "channels":"id text,brand_id text,channel_type text",
 "conversations":"id text,brand_id text,customer_id text,channel_id text,channel text,status text,last_customer_message_at timestamptz,last_agent_reply_at timestamptz",
 "messages":"conversation_id text,sender_type text,agent_id text,created_at timestamptz",
}


def read_fixture(orders, payments, touches=(), start=START, staff_entries=(), staff_sessions=()):
    values={"brands":[{"id":"b1","slug":"carboncraft"},{"id":"b2","slug":"other"}],
            "agents":[{"id":"a1","role":"admin"}],"customer_pilot_staff_entries":list(staff_entries),
            "customer_pilot_sessions":list(staff_sessions),"orders":orders,"payments":payments,"ad_referrals":list(touches),
            "conversations":[{"id":"conv1","brand_id":"b1","customer_id":"c1","channel_id":"ch1","channel":"whatsapp"}],
            "channels":[{"id":"ch1","brand_id":"b1","channel_type":"whatsapp"}]}
    return read_sql_fixture(MODULE.booking_evidence_sql(start, END),values)


def read_sql_fixture(query,values):
    ctes=[]
    for table, rows in values.items():
        payload=json.dumps(rows).replace("'","''")
        ctes.append(f"{table} AS (SELECT * FROM jsonb_to_recordset('{payload}'::jsonb) AS t({SCHEMAS[table]}))")
    sql="WITH "+",\n".join(ctes)+",\n"+query.strip()[5:]
    proc=subprocess.run(["docker","exec","-i","carboncraft_postgres","psql","-U","carboncraft",
       "-d","carboncraft_db","-X","-q","-t","-A","-v","ON_ERROR_STOP=1"],
       input="BEGIN READ ONLY; SET LOCAL statement_timeout='10s';\n"+sql+";\nROLLBACK;",text=True,capture_output=True,timeout=20)
    if proc.returncode:
        raise AssertionError("fixture_query_failed: "+proc.stderr)
    return json.loads(proc.stdout)


class WindowTests(unittest.TestCase):
    def test_invalid_windows_rejected(self):
        for a,b in [(datetime(2026,9,14),END),(END,START)]:
            with self.assertRaises(ValueError):MODULE.booking_evidence_sql(a,b)

    def test_string_adapter_and_workload_require_timezone(self):
        self.assertEqual(MODULE.build_growth_measurement_sql(START.isoformat(),END.isoformat()),MODULE.booking_evidence_sql(START,END))
        with self.assertRaises(ValueError):MODULE.build_workload_sql("2026-09-14T10:00:00")


@unittest.skipUnless(os.environ.get("CARBONCRAFT_GROWTH_SQL_TESTS")=="1","opt-in PostgreSQL fixture check")
class EvidenceSQLTests(unittest.TestCase):
    def test_provider_capture_once_despite_balance_and_repeat(self):
        payments=[fixture_payment(),fixture_payment(id="p2",payment_type="balance",amount=1999),
                  fixture_payment(id="p3",verified_at="2026-09-14T03:00:00Z")]
        r=read_fixture([fixture_order()],payments)
        self.assertEqual(len(r["orders"]),1)
        self.assertEqual(r["orders"][0]["payment_evidence"],"provider_captured")
        self.assertEqual(r["orders"][0]["verified_upfront_inr"],1000)

    def test_unmigrated_schema_keeps_india_measurement_available(self):
        old=SCHEMAS["orders"]
        try:
            SCHEMAS["orders"]=old.replace("currency text,market text,", "")
            r=read_fixture([fixture_order()],[fixture_payment()])
            self.assertEqual(r["orders"][0]["verified_upfront_inr"],1000)
            self.assertEqual(r["orders"][0]["currency"],"INR")
        finally:
            SCHEMAS["orders"]=old

    def test_aed_receipts_separated_and_currency_mismatch_rejected(self):
        o=fixture_order(currency="AED",market="AE",amount=349,advance_amount=349,advance_paid=349)
        p=fixture_payment(currency="AED",amount=349,verified_amount=349,
          gateway_response={"status":"captured","currency":"AED","amount":34900,"order_id":"rp1","id":"pay1"})
        r=read_fixture([o],[p])
        self.assertEqual(r["orders"],[])
        self.assertEqual(len(r["international_orders"]),1)
        row=r["international_orders"][0]
        self.assertEqual((row["currency"],row["market"],row["verified_upfront"]),("AED","AE",349))
        self.assertIsNone(row["verified_upfront_inr"])
        for wrong in [{**p,"currency":"INR"},{**p,"gateway_response":{**p["gateway_response"],"currency":"INR"}}]:
            self.assertEqual(read_fixture([o],[wrong])["international_orders"],[])

    def test_manual_requires_verifier_expected_amount_and_verification(self):
        o=fixture_order(source="dashboard",verified_by_agent_id="a1",razorpay_order_id=None)
        p=fixture_payment(razorpay_payment_id=None,razorpay_order_id=None,gateway_response=None)
        r=read_fixture([o],[p]);self.assertEqual(r["orders"][0]["payment_evidence"],"staff_verified")
        for oc,pc in [({"verified_by_agent_id":None},{}),({}, {"verified_at":None}),
                      ({},{"status":"pending"}),({},{"amount":500}),
                      ({"awaiting_payment_verification":True},{}),({}, {"verified_amount":None})]:
            with self.subTest(oc=oc,pc=pc):
                self.assertEqual(read_fixture([{**o,**oc}],[{**p,**pc}])["orders"],[])

    def test_mira_admin_receipt_requires_durable_same_order_action(self):
        o=fixture_order(source="whatsapp",verified_by_agent_id="a1",razorpay_order_id=None)
        p=fixture_payment(razorpay_payment_id=None,razorpay_order_id=None,
            gateway_response={"mechanism":"manual_upi_qr","staff_entry_id":"e1",
                "verified_by":"a1","verification_source":"admin_receipt_attestation"})
        entry={"id":"e1","session_id":"s1","result":{"ledger_saved":True,"executed_by":"a1",
            "action_request":{"kind":"record_qr_advance"},
            "action_preview":{"order_id":"o1","amount_inr":"1000.00"}}}
        sessions=[{"id":"s1","conversation_id":"conv1"}]
        def check(oc=None,pc=None,entries=None,ss=None):
            return read_fixture([{**o,**(oc or {})}],[{**p,**(pc or {})}],
                staff_entries=[entry] if entries is None else entries,
                staff_sessions=sessions if ss is None else ss)
        r=check();self.assertEqual(len(r["orders"]),1)
        self.assertEqual(r["orders"][0]["payment_evidence"],"staff_verified")
        self.assertEqual(r["diagnostics"]["unverified_success"],0)
        self.assertEqual(check(entries=[])["orders"],[])
        self.assertEqual(check(ss=[])["orders"],[])
        for key,value in [("staff_entry_id","other"),("verified_by","other"),
                ("verification_source","customer_claim"),("mechanism","native")]:
            self.assertEqual(check(pc={"gateway_response":{**p["gateway_response"],key:value}})["orders"],[])
        for key,value in [("ledger_saved",False),("executed_by","other")]:
            bad=copy.deepcopy(entry);bad["result"][key]=value
            self.assertEqual(check(entries=[bad])["orders"],[])
        for key,value in [("order_id","other"),("amount_inr","999"),("amount_inr","bad")]:
            bad=copy.deepcopy(entry);bad["result"]["action_preview"][key]=value
            self.assertEqual(check(entries=[bad])["orders"],[])
        for change in [{"awaiting_payment_verification":True},{"customer_id":"other"},
                {"conversation_id":"other"},{"brand_id":"b2"}]:
            self.assertEqual(check(oc=change)["orders"],[])
        for change in [{"verified_at":None},{"status":"pending"},{"amount":500},
                {"razorpay_payment_id":"not-manual"}]:
            self.assertEqual(check(pc=change)["orders"],[])
        # The new evidence path still cannot count a second booking on a later day.
        r=read_fixture([o],[p],start=datetime.fromisoformat("2026-09-14T03:00:00+00:00"),
            staff_entries=[entry],staff_sessions=sessions)
        self.assertEqual(r["orders"],[])

    @staticmethod
    def native_fixture():
        o = fixture_order(source="whatsapp", razorpay_order_id=None, acquisition={})
        p = fixture_payment(razorpay_payment_id=None, razorpay_order_id=None,
            upi_id="txn-native", bank_reference="CCAp1", gateway_response={
                "mechanism":"native", "pilot":{"production_order":True,
                    "customer_id":"c1","conversation_id":"conv1","channel_id":"ch1"},
                "receipt":{"status":"success","currency":"INR","amount_paise":100000,
                    "offset":100,"transaction_id":"txn-native"}})
        return o,p

    def test_native_production_receipt_distinct_and_no_invented_attribution(self):
        o,p = self.native_fixture()
        r = read_fixture([o],[p])
        self.assertEqual(len(r["orders"]),1)
        self.assertEqual(r["orders"][0]["payment_evidence"],"native_whatsapp_verified")
        self.assertEqual(r["orders"][0]["verified_upfront_inr"],1000)
        self.assertEqual(r["orders"][0]["acquisition"],{})
        self.assertEqual(r["orders"][0]["touches"],[])
        self.assertEqual(r["diagnostics"]["unverified_success"],0)

    def test_native_receipt_requires_exact_receipt_and_identity_bindings(self):
        cases = [
            ("receipt", "status", "pending"), ("receipt", "currency", "USD"),
            ("receipt", "amount_paise", 100001), ("receipt", "amount_paise", "100000"),
            ("receipt", "amount_paise", "bad"), ("receipt", "offset", 1),
            ("receipt", "offset", "100"), ("receipt", "transaction_id", "another"),
            ("pilot", "customer_id", "other"), ("pilot", "conversation_id", "other"),
            ("pilot", "channel_id", "other"), ("pilot", "production_order", False),
            ("pilot", "production_order", "true"), ("pilot", "receipt_probe", True),
        ]
        for group,key,value in cases:
            with self.subTest(group=group,key=key,value=value):
                o,p = self.native_fixture()
                p["gateway_response"][group][key] = value
                r = read_fixture([o],[p])
                self.assertEqual(r["orders"],[])
                self.assertEqual(r["diagnostics"]["unverified_success"],1)
        for change in [{"verified_at":None},{"verified_amount":None},{"bank_reference":"other"},
                       {"upi_id":""},{"error_code":"receipt_reconciliation"},{"brand_id":"b2"}]:
            with self.subTest(change=change):
                o,p = self.native_fixture()
                self.assertEqual(read_fixture([o],[{**p,**change}])["orders"],[])
        for key,value in [("source","website"),("customer_id","other"),("conversation_id","other"),
                          ("brand_id","b2"),("status","cancelled"),("advance_paid",0)]:
            o,p = self.native_fixture()
            self.assertEqual(read_fixture([{**o,key:value}],[p])["orders"],[])
        for key,value in [("mechanism","hosted_link"),("reconciliation",{"reason":"review"})]:
            o,p = self.native_fixture()
            p["gateway_response"][key] = value
            self.assertEqual(read_fixture([o],[p])["orders"],[])

    def test_native_refunds_tests_duplicate_transaction_and_balances_excluded(self):
        o,p = self.native_fixture()
        self.assertEqual(read_fixture([o],[{**p,"refunded_at":"2026-09-14T03:00:00Z"}])["orders"],[])
        self.assertEqual(read_fixture([o],[{**p,"payment_type":"balance"}])["orders"],[])
        other = copy.deepcopy(p)
        other.update(id="p2",order_id="o2",bank_reference="CCAp2")
        r=read_fixture([o,{**o,"id":"o2","order_number":"TEST-2"}],[p,other])
        self.assertEqual(r["orders"],[])
        self.assertEqual(r["diagnostics"]["unverified_success"],2)
        # An earlier native receipt remains the first booking, not a later one.
        earlier={**p,"created_at":"2026-09-13T02:00:00Z","verified_at":"2026-09-13T02:00:00Z"}
        self.assertEqual(read_fixture([{**o,"created_at":"2026-09-13T00:00:00Z"}],[earlier])["orders"],[])

    def test_authorized_or_malformed_gateway_never_becomes_manual(self):
        for response in [{"status":"authorized"},{"status":"captured","amount":"not-money"}]:
            r=read_fixture([fixture_order(verified_by_agent_id="a1")],[fixture_payment(gateway_response=response)])
            self.assertEqual(r["orders"],[])
            self.assertEqual(r["diagnostics"]["unverified_success"],1)

    def test_refund_and_cross_brand_do_not_count(self):
        for p in [fixture_payment(refunded_at="2026-09-14T05:00:00Z"),fixture_payment(brand_id="b2")]:
            self.assertEqual(read_fixture([fixture_order()],[p])["orders"],[])
        self.assertEqual(read_fixture([fixture_order()],[fixture_payment(refunded_at="2026-09-14T05:00:00Z")])["diagnostics"]["refund_review"],1)

    def test_earlier_paid_order_cannot_be_reacquired(self):
        r=read_fixture([fixture_order(created_at="2026-09-13T00:00:00Z")],
          [fixture_payment(id="p0",created_at="2026-09-13T02:00:00Z",verified_at="2026-09-13T02:00:00Z"),fixture_payment()])
        self.assertEqual(r["orders"],[])

    def test_touch_window_identity_and_acquisition_survive_without_customer_export(self):
        touch=dict(customer_id="c1",brand_id="b1",received_at="2026-09-14T01:40:00Z",
                   channel="whatsapp",source_type="ad",source_id="123",ad_slug="w02-trader")
        touches=[touch,{**touch,"brand_id":"b2"},{**touch,"customer_id":"another"},
                 {**touch,"received_at":"2026-09-14T03:00:00Z"},{**touch,"received_at":"2026-09-01T01:00:00Z"}]
        row=read_fixture([fixture_order()],[fixture_payment()],touches)["orders"][0]
        self.assertEqual(len(row["touches"]),1)
        self.assertEqual(row["touches"][0]["ad_id"],"123")
        self.assertEqual(row["acquisition"]["first_touch_at"],"2026-09-14T01:30:00Z")
        self.assertNotIn("customer_id",row)
        self.assertNotIn("brand_id",row)

    def test_workload_uses_staffed_time_and_first_waiting_message(self):
        def conv(id,**kw):
            v=dict(id=id,brand_id="b1",channel="whatsapp",status="waiting",last_agent_reply_at=None,
                   last_customer_message_at="2026-09-13T17:00:00Z");v.update(kw);return v
        values={"brands":[{"id":"b1","slug":"carboncraft"}],
            "conversations":[conv("old",last_agent_reply_at="2026-09-13T10:00:00Z",last_customer_message_at="2026-09-14T00:00:00Z"),
              conv("new"),conv("done",last_agent_reply_at="2026-09-13T19:00:00Z"),conv("closed",status="closed")],
            "messages":[{"conversation_id":"old","sender_type":"customer","created_at":"2026-09-13T12:00:00Z"},
              {"conversation_id":"old","sender_type":"customer","created_at":"2026-09-14T00:00:00Z"},
              {"conversation_id":"new","sender_type":"customer","created_at":"2026-09-13T17:00:00Z"},
              {"conversation_id":"done","sender_type":"agent","agent_id":"a1","created_at":"2026-09-13T19:00:00Z"}],
            "ad_referrals":[]}
        r=read_sql_fixture(MODULE.build_workload_sql("2026-09-14T04:00:00Z"),values)
        self.assertFalse(r["within_service_hours"])
        self.assertEqual(r["active_conversations_24h"],3)
        self.assertEqual(r["unanswered_24h"],2)
        self.assertEqual(r["unanswered_over_30_staffed_minutes"],1)
        self.assertEqual(r["oldest_unanswered_staffed_minutes"],150)
        self.assertEqual(r["humans_responding_24h"],1)


if __name__=="__main__":unittest.main()
