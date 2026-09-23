"""Fixture-only evaluation of the real legacy monetary SQL expressions."""
import os
from pathlib import Path
import re
import subprocess
import unittest

BASE=Path(__file__).parents[1]/'app/services'
FILES=('analytics_service.py','performance_service.py','snapshot_service.py','website_analytics_service.py')

def monetary_expressions():
    for name in FILES:
        source=(BASE/name).read_text()
        for line in source.splitlines():
            if 'COALESCE(SUM(' not in line and 'COALESCE(AVG(' not in line:
                continue
            if not any(token in line for token in ('amount)', 'advance_paid')):
                continue
            start=line.index('COALESCE(')
            depth=0
            for end in range(start,len(line)):
                depth += (line[end]=='(')-(line[end]==')')
                if depth==0 and end>start+8:
                    yield name,line[start:end+1].replace('{REVENUE_EXCLUDED_SQL}', "('cancelled','refunded')")
                    break

class CurrencyAggregateTests(unittest.TestCase):
    def test_every_monetary_expression_is_currency_filtered(self):
        expressions=list(monetary_expressions())
        self.assertGreaterEqual(len(expressions),15)
        for name,sql in expressions:
            with self.subTest(file=name,sql=sql):
                self.assertIn("='INR'",sql)

    @unittest.skipUnless(os.environ.get('CARBONCRAFT_GROWTH_SQL_TESTS')=='1','PostgreSQL fixture opt-in')
    def test_mixed_native_money_never_sums_or_averages_together(self):
        for name,expr in monetary_expressions():
            # INR100 + AED49 must produce INR100, not149 (or74.5average).
            alias='p' if 'p.amount' in expr else 'o' if 'o.amount' in expr else 'orders'
            sql=f"SELECT {expr} FROM (VALUES (100::numeric,100::numeric,0::numeric,'INR','confirmed','advance'),(49,49,0,'AED','confirmed','advance')) AS {alias}(amount,advance_paid,balance_paid,currency,status,payment_type);"
            r=subprocess.run(['docker','exec','-i','carboncraft_postgres','psql','-U','carboncraft','-d','carboncraft_db','-X','-q','-t','-A','-v','ON_ERROR_STOP=1'],input='BEGIN READ ONLY;\n'+sql+'\nROLLBACK;',text=True,capture_output=True,timeout=20)
            with self.subTest(file=name,expression=expr):
                self.assertEqual(r.returncode,0,r.stderr)
                self.assertEqual(float(r.stdout.strip()),100)
