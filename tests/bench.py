import sys, os, uuid, asyncio, json, importlib.util
from pathlib import Path
base=Path(__file__).resolve().parent.parent
os.chdir(base);sys.path.insert(0,str(base))
import importer as imp
path,mode,buf,skip,span=sys.argv[1:6]
spec=importlib.util.spec_from_file_location('subject',path)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
clip={'name':'fixture.mov'}
fixture=Path('state/bench/fixture.mov')
if mode!='wifi':
    clip['size']=fixture.stat().st_size
else:
    source = os.environ.get('TAKEPORT_TEST_CLIP')
    if not source: raise SystemExit('Set TAKEPORT_TEST_CLIP to an authorized test filename.')
    clip=next(c for c in json.loads((imp.STATE/'clips.json').read_text()) if c['name']==source)
class Local:
    def __init__(self):self.n=0;self.total=0
    async def fopen(self,p,m):
        await asyncio.sleep(.008)
        return fixture.open('rb')
    async def fseek(self,h,n):
        await asyncio.sleep(.008);h.seek(n)
    async def fclose(self,h):h.close()
    async def fread(self,h,n):
        data=h.read(n)
        await asyncio.sleep(.009+len(data)/float(mode)/1000000)
        self.total+=len(data);self.n+=1
        return data
async def play(url):
    proc=await asyncio.create_subprocess_exec(os.environ.get('BENCH_PLAYER','state/bench/frames'),url,buf,skip,span)
    if await proc.wait():raise RuntimeError('play failed')
async def main():
    if mode!='wifi':
        fake=Local()
        s=module.Stream(fake,'/Documents/'+clip['name'],clip['size'])
        async with await asyncio.start_server(s.send,'127.0.0.1',0) as server:
            await play('http://127.0.0.1:'+str(server.sockets[0].getsockname()[1])+s.route)
            if hasattr(s,'cache'):await s.cache.close()
            print('reads',fake.n,'MB',fake.total/1e6)
    else:
        serial=json.loads((base/'device.json').read_text())['serial']
        for i in range(120):
            if any(d.serial==serial and d.connection_type=='Network' for d in await imp.list_devices()):break
            await asyncio.sleep(2)
        else:raise RuntimeError('offline')
        session='preview-'+str(uuid.uuid4())+'.json'
        task=asyncio.create_task(module.serve(clip['id'],session))
        try:
            for _ in range(300):
                if task.done():await task
                if (imp.STATE/session).exists():break
                await asyncio.sleep(.1)
            await play(json.loads((imp.STATE/session).read_text())['url'])
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            (imp.STATE/session).unlink(missing_ok=True)
            (imp.STATE/(session+'.buffer')).unlink(missing_ok=True)
asyncio.run(main())
