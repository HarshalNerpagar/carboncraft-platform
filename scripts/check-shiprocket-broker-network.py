"""Verify the real Docker-to-host verification path without sending any OTP.

Use --configure-firewall once after installing the private host broker. Run this
check before enabling an invited trial and after any container/network recreation.
It never creates addresses, requests codes or books couriers.
"""
import argparse
import ipaddress
import json
import subprocess
from urllib.parse import urlparse

CONTAINERS = ('carboncraft_backend', 'carboncraft_queue_worker', 'carboncraft_scheduler')
CHECK = r'''
import asyncio,json,os,httpx
async def main():
 base=os.environ['SR_PICKUP_BROKER_URL'].rstrip('/')
 async with httpx.AsyncClient(timeout=10,trust_env=False) as client:
  denied=await client.get(base+'/status',headers={'Authorization':'Bearer invalid'})
  assert denied.status_code==401, 'Private broker authentication is not enforced'
  response=await client.get(base+'/status',headers={'Authorization':'Bearer '+os.environ['SR_PICKUP_BROKER_TOKEN']})
  assert response.status_code==200, 'Private broker is unreachable or its token differs'
  data=response.json()
  assert data.get('state')=='connected' and data.get('verified') is True, 'Seller session is not ready'
  print(json.dumps({'connected':True,'bearer_enforced':True,'production_enabled':os.environ.get('SR_FORWARD_PICKUP_ENABLED')=='true'}))
asyncio.run(main())
'''


def inspect(*args):
    return json.loads(subprocess.check_output(['docker','inspect',*args],text=True))[0]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configure-firewall',action='store_true')
    args=parser.parse_args()
    network=json.loads(subprocess.check_output(['docker','network','inspect','carboncraft_network'],text=True))[0]
    config=network['IPAM']['Config']
    assert len(config)==1 and config[0]=={'Subnet':'172.18.0.0/16','Gateway':'172.18.0.1'}, 'Review changed Docker network before configuring broker access'
    assert network['Driver']=='bridge'
    bridge=network['Options'].get('com.docker.network.bridge.name') or 'br-'+network['Id'][:12]
    assert len(bridge)<=15
    for name in CONTAINERS:
        env=dict(value.split('=',1) for value in inspect(name)['Config']['Env'] if '=' in value)
        address=urlparse(env.get('SR_PICKUP_BROKER_URL',''))
        assert address.scheme=='http' and address.hostname==config[0]['Gateway'] and address.port==8756 and not address.username and not address.password, 'Broker URL is not the private Docker gateway'
    if args.configure_firewall:
        subprocess.run(['ufw','allow','in','on',bridge,'from',config[0]['Subnet'],'to',config[0]['Gateway'],'port','8756','proto','tcp','comment','CarbonCraft private courier verification'],check=True)
    for name in CONTAINERS:
        result=subprocess.run(['docker','exec','-i',name,'python','-'],input=CHECK,text=True,capture_output=True)
        if result.returncode:
            # Do not echo environment, URLs with tokens or provider exceptions.
            raise SystemExit('Private broker connection check failed in '+name)
        data=json.loads(result.stdout)
        print(json.dumps({'container':name,**data}))


if __name__=='__main__':
    main()
