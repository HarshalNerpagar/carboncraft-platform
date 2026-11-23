#!/usr/bin/env python3
"""One-time move of Mira's self-review state out of the hot config row (and back, for a rollback).

The backend reads learning_review from system_settings row 2 (customer_pilot_review_store) and falls back to the
hot row (id 1) until row 2 has it. This script makes that permanent: it copies learning_review into row 2 and
removes it from row 1, in one transaction, so every claim and poll stops reading about 91 KB it never uses.

    python3 scripts/mira_move_learning_review.py            # dry run: sizes only, changes nothing
    python3 scripts/mira_move_learning_review.py --apply    # move (run only AFTER the backend release that reads row 2)
    python3 scripts/mira_move_learning_review.py --reverse --apply   # rollback: put it back in row 1 (BEFORE rolling back the image)

Order matters. Moving while the old image is live makes the old self-review start from an empty state.
Reversing after the old image is back loses nothing either way, but the old dashboard card is empty until it runs.
Row 2 is created as a copy of row 1's plain settings with customer_pilot = {} and qualification_flow_live = NULL;
nothing else reads it (every reader selects id 1).
"""
import argparse
import subprocess
import sys

PSQL = ['docker', 'exec', '-i', 'carboncraft_postgres', 'psql', '-U', 'carboncraft', '-d', 'carboncraft_db',
        '-v', 'ON_ERROR_STOP=1', '-X', '-q', '-At']

SIZES = """select id, coalesce(length(customer_pilot::text), 0),
       coalesce(length((customer_pilot->'learning_review')::text), 0),
       coalesce(length((customer_pilot->'lesson_evals')::text), 0)
  from system_settings where id in (1, 2) order by id;"""

FORWARD = """
begin;
select 1 from system_settings where id = 1 for update;
insert into system_settings
  select (jsonb_populate_record(null::system_settings,
          to_jsonb(s) || '{"id": 2, "customer_pilot": {}, "qualification_flow_live": null}'::jsonb)).*
    from system_settings s where s.id = 1
  on conflict (id) do nothing;
select 1 from system_settings where id = 2 for update;
-- copy only when row 2 has no state yet: a state the new code already wrote is newer than the hot copy
update system_settings c
   set customer_pilot = coalesce(c.customer_pilot, '{}'::jsonb) || jsonb_build_object('learning_review', h.customer_pilot->'learning_review')
  from system_settings h
 where c.id = 2 and h.id = 1 and jsonb_exists(h.customer_pilot, 'learning_review')
   and not jsonb_exists(coalesce(c.customer_pilot, '{}'::jsonb), 'learning_review');
-- strip the hot copy only once row 2 holds the state
update system_settings set customer_pilot = customer_pilot - 'learning_review'
 where id = 1 and jsonb_exists(customer_pilot, 'learning_review')
   and jsonb_exists((select customer_pilot from system_settings where id = 2), 'learning_review');
commit;
"""

REVERSE = """
begin;
select 1 from system_settings where id = 1 for update;
select 1 from system_settings where id = 2 for update;
update system_settings h
   set customer_pilot = coalesce(h.customer_pilot, '{}'::jsonb) || jsonb_build_object('learning_review', c.customer_pilot->'learning_review')
  from system_settings c
 where h.id = 1 and c.id = 2 and jsonb_exists(c.customer_pilot, 'learning_review');
update system_settings set customer_pilot = customer_pilot - 'learning_review'
 where id = 2 and jsonb_exists(customer_pilot, 'learning_review')
   and jsonb_exists((select customer_pilot from system_settings where id = 1), 'learning_review');
commit;
"""


def psql(sql, *, read_only):
    env = ['-e', 'PGOPTIONS=-c default_transaction_read_only=on'] if read_only else []
    command = PSQL[:3] + env + PSQL[3:]
    out = subprocess.run(command, input=sql, capture_output=True, text=True)
    if out.returncode:
        sys.exit('psql failed: ' + out.stderr.strip()[:400])
    return out.stdout.strip()


def show(label):
    print(label)
    for line in psql(SIZES, read_only=True).splitlines():
        row, total, review, evals = line.split('|')
        print(f'  row {row}: customer_pilot {int(total):,} chars, learning_review {int(review):,}, lesson_evals {int(evals):,}')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--apply', action='store_true', help='write; without it nothing changes')
    parser.add_argument('--reverse', action='store_true', help='move learning_review back into row 1 (rollback)')
    args = parser.parse_args()
    show('before:')
    if not args.apply:
        print('dry run: nothing changed (add --apply)')
        return
    psql(REVERSE if args.reverse else FORWARD, read_only=False)
    show('after:')


if __name__ == '__main__':
    main()
