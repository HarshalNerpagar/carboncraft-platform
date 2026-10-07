"""Read-only, aggregate offer report. No raw customer records leave this process.

Run inside the verified API image: python -m app.services.advance_offer_report --since ISO
Uses the same qualifying-payment contract as the growth dashboard.
"""
import argparse
import asyncio
import json
from datetime import datetime, timezone, timedelta
from sqlalchemy import text
from app.core.database import async_session_maker, engine
from app.services.advance_offer import EXPERIMENT
from app.services.growth_measurement import booking_evidence_sql

async def report(since, now):
    async with async_session_maker() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        await db.execute(text("SET LOCAL statement_timeout='20s'"))
        exposure=(await db.execute(text("""SELECT w.meta->>'advance_variant' AS variant,
          w.meta->>'advance_visitor' AS visitor, min(w.created_at) AS first_at
          FROM website_events w JOIN brands b ON b.id=w.brand_id
          WHERE b.slug='carboncraft' AND w.event='advance_offer_exposure'
          AND w.meta->>'advance_experiment'=:experiment AND w.created_at BETWEEN :since AND :now
          AND w.meta->>'advance_visitor' ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
          GROUP BY variant,visitor"""),dict(experiment=EXPERIMENT,since=since,now=now))).mappings().all()
        canonical=(await db.execute(text(booking_evidence_sql(since,now)))).scalar_one()
        if isinstance(canonical,str):canonical=json.loads(canonical)
        payments={o['order_number']:o for o in canonical['orders']}
        links=(await db.execute(text("""SELECT o.order_number, i.cart->'advance_offer'->>'variant' AS variant,
          i.cart->'advance_offer'->>'visitor_id' AS visitor,i.amount_minor,i.created_at,
          (i.cart->>'tier'='classic' AND i.cart->>'kind'='catalog' AND i.cart->>'paymentOption'='advance') AS eligible
          FROM journey_checkout_intents i JOIN orders o ON o.id=i.order_id AND o.brand_id=i.brand_id
          JOIN brands b ON b.id=i.brand_id
          WHERE b.slug='carboncraft' AND i.created_at BETWEEN :since AND :now
          AND i.cart->'advance_offer'->>'experiment'=:experiment AND i.state='order_linked'
          AND i.provider='razorpay' AND i.provider_order_id=o.razorpay_order_id AND i.currency='INR'"""),dict(experiment=EXPERIMENT,since=since,now=now))).mappings().all()
    arms={v:{'variant':v,'exposed_visitors':0,'mature_7d_visitors':0,'mature_7d_bookers':0,'converted_visitors':0,
        'first_paid_orders':0,'verified_upfront_inr':0,'booked_value_inr':0,'paid_without_exposure':0,
        'ineligible_paid_orders':0,'fully_paid_orders':0} for v in ('control_1000','treatment_500')}
    exposed={v:{} for v in arms};converted={v:set() for v in arms};converted7={v:set() for v in arms};seen=set()
    for row in exposure:
        if row['variant'] in arms:exposed[row['variant']][row['visitor']]=row['first_at']
    for row in links:
        v=row['variant'];p=payments.get(row['order_number'])
        if v not in arms or not p or row['order_number'] in seen or p['payment_evidence']!='provider_captured' or round(float(p['verified_upfront'])*100)!=row['amount_minor']:continue
        seen.add(row['order_number'])
        if not row['eligible']:
            arms[v]['ineligible_paid_orders']+=1;continue
        arms[v]['first_paid_orders']+=1
        arms[v]['verified_upfront_inr']+=float(p['verified_upfront'])
        arms[v]['booked_value_inr']+=float(p['order_value'])
        arms[v]['fully_paid_orders']+=p['payment_status']=='fully_paid'
        if row['visitor'] in exposed[v] and exposed[v][row['visitor']]<=datetime.fromisoformat(p['first_paid_at']):
            converted[v].add(row['visitor'])
            first=exposed[v][row['visitor']]
            if first<=now-timedelta(days=7) and datetime.fromisoformat(p['first_paid_at'])<=first+timedelta(days=7):converted7[v].add(row['visitor'])
        else:arms[v]['paid_without_exposure']+=1
    for v,a in arms.items():
        a['exposed_visitors']=len(exposed[v]);a['converted_visitors']=len(converted[v])
        a['mature_7d_visitors']=sum(t<=now-timedelta(days=7) for t in exposed[v].values())
        a['mature_7d_bookers']=len(converted7[v])
        a['mature_7d_booking_rate']=len(converted7[v])/a['mature_7d_visitors'] if a['mature_7d_visitors'] else None
        a['early_booking_rate']=len(converted[v])/len(exposed[v]) if exposed[v] else None
    return {'experiment':EXPERIMENT,'since':since.isoformat(),'observed_at':now.isoformat(),'source_status':'available',
        'mode':'database_read_only','unit':'randomly_assigned_browser_with_recorded_offer_exposure',
        'arms':list(arms.values()),'assignment_overlap':len(set(exposed['control_1000'])&set(exposed['treatment_500'])),
        'limitations':['Early outcomes have unequal maturity until cohort follow-up.','A browser identifier is not verified cross-device customer identity.','Shared Meta spend does not provide exact arm CPA.','Missing exposure remains missing; verified payment is retained separately.','Staff-assisted orders lacking an exact offer link remain unassigned.']}

async def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--since',required=True)
    args=parser.parse_args();since=datetime.fromisoformat(args.since)
    if since.tzinfo is None:raise ValueError('since needs a timezone')
    try:print(json.dumps(await report(since,datetime.now(timezone.utc)),default=str))
    finally:await engine.dispose()

if __name__=='__main__':asyncio.run(main())
