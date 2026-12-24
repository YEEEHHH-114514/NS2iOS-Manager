"""Offline update tests. No calls to an actual device or signing service."""
import asyncio
import tempfile
from pathlib import Path
import sys

sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import deploy


async def tests(temp):
    version,titles=deploy.package(sys.argv[2])
    assert len(titles)==2
    a,b=titles
    seen=[]
    class Fake:
        async def exists(self,name):
            return name.endswith(a)
    async def fake_send(fs,path,replace,cancel):
        assert not replace and not cancel()
        seen.append(path)
    deploy.send=fake_send
    deploy.emit=lambda **event:None
    entry=dict(size=titles[b][0],path='expected',shaders=['b-'+titles[b][1]+'.img'])
    lib={'games':[dict(id=b,alias='demo',data=[entry])]}
    stop=temp/'stop'
    await deploy.deliver(Fake(),titles,lib,stop)
    assert seen==['expected']
    lib['games'][0]['data'].append(entry)
    await deploy.deliver(Fake(),titles,lib,stop)
    assert seen==['expected']
    async def different(cache):
        return {'token':'other-device','build':version}
    deploy.observe=different
    try:
        await deploy.run(['sync',sys.argv[2],'original',str(stop)],temp)
    except ValueError as ex:
        assert '设备' in str(ex)
    else:
        raise AssertionError('did not reject changed identity')
    stop.touch()
    try:
        await deploy.run(['sync',sys.argv[2],'original',str(stop)],temp)
    except ValueError as ex:
        assert '停止' in str(ex)
    else:
        raise AssertionError('stop failed')
    print('PASS: package, missing-only delivery, ambiguous source, changed device, cancel')


with tempfile.TemporaryDirectory() as temp:
    asyncio.run(tests(Path(temp)))
