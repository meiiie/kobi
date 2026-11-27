"""Drive a packaged Windows camera session through reconnects, missing audio and worker restart."""
import argparse
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
from tempfile import TemporaryDirectory
import uuid

from playwright.sync_api import expect, sync_playwright
from benchmark_live import browser_check


def check(package, output):
    with TemporaryDirectory() as tmp, sync_playwright() as driver:
        cert, key = browser_check.certificate(Path(tmp))
        port = browser_check.local_port()
        base = f'https://127.0.0.1:{port}'
        keys = {role: secrets.token_urlsafe(32) for role in ('source','watch')}
        env = {k:v for k,v in os.environ.items() if not k.startswith('BABY_')}
        env.update(BABY_LAN_HOST='127.0.0.1', PORT=str(port), BABY_TLS_CERT=str(cert), BABY_TLS_KEY=str(key),
                   BABY_SOURCE_KEY=keys['source'], BABY_WATCH_KEY=keys['watch'])
        def start_server():
            return subprocess.Popen([package/'runtime/node.exe','server.mjs'], cwd=package, env=env,
                                    creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.DEVNULL)
        server = start_server()
        result={}
        watch=source=None
        try:
            browser_check.wait_for_server(base,server,ssl.create_default_context(cafile=str(cert)))
            options=dict(channel='chrome',args=[*browser_check.LOOPBACK_ARGS,
                '--disable-background-timer-throttling','--disable-renderer-backgrounding',
                '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required'])
            browser=driver.chromium.launch(**options)
            sender=driver.chromium.launch(**options)
            ctx=browser.new_context(ignore_https_errors=True)
            watch,source=ctx.new_page(),sender.new_page(ignore_https_errors=True)
            for page in (watch,source):
                page.add_init_script("""window.RTCPeerConnection=new Proxy(RTCPeerConnection, {
                    construct(target,args){return window.currentRTC=new target(...args)}
                }); window.AudioContext=new Proxy(AudioContext,{construct(target,args){return window.auditAudio=new target(...args)}})""")
            watch.goto(base)
            source.goto(base+'/capture')
            watch.locator('#key').fill(keys['watch'])
            watch.locator('#connect').click()
            expect(watch.locator('#state')).to_have_attribute('data-state','waiting')
            calls=[]
            last_headers={}
            def observed(response):
                kind=response.url.rsplit('/',1)[-1]
                if kind in ('cry','beats','pose','face') and response.ok:
                    calls.append(kind)
                    last_headers.update(response.request.headers)
            watch.on('response',observed)
            def connect():
                source.locator('#key').fill(keys['source'])
                source.locator('#connect').click()
                watch.bring_to_front()
                try:
                    expect(watch.locator('#state')).to_have_attribute('data-state','live',timeout=18000)
                except AssertionError:
                    for role,page in [('watch',watch),('source',source)]:
                        print(role,ascii(page.evaluate("""async () => {
                          const pc=window.currentRTC,v=document.querySelector('#video');
                          const stats=pc?Array.from((await pc.getStats()).values()):[];
                          return {state:document.querySelector('#state').dataset.state,hidden:document.hidden,
                            problem:document.querySelector('#problem').textContent,rtc:pc?.connectionState,
                            signaling:pc?.signalingState,width:v.videoWidth,paused:v.paused,
                            tracks:v.srcObject?.getTracks().map(t=>[t.kind,t.muted,t.readyState]),
                            frames:stats.filter(r=>r.kind==='video'&&r.type.endsWith('-rtp')).map(r=>[r.type,r.framesDecoded,r.framesSent])};
                        }""")),flush=True)
                    raise
            def disconnect():
                source.locator('#disconnect').click()
                expect(watch.locator('#state')).to_have_attribute('data-state','unavailable',timeout=8000)
            connect()
            watch.wait_for_timeout(3000)
            assert 'face' in calls and 'pose' in calls and not set(calls).intersection({'cry','beats'})
            expect(watch.locator('#analyze-audio')).to_be_disabled()
            result['no_microphone_visual_only']=True
            disconnect()
            source.locator('#microphone').check()
            for i in range(10):
                calls.clear()
                connect()
                with watch.expect_response(lambda r:r.url.endswith('/api/beats') and r.ok,timeout=12000):
                    expect(watch.locator('#analyze-audio')).to_have_attribute('aria-pressed','true')
                for _ in range(20):
                    if set(calls)=={'cry','beats','face','pose'}: break
                    watch.wait_for_timeout(150)
                assert set(calls)=={'cry','beats','face','pose'}, calls
                print('Reconnected',i+1,flush=True)
                if i<9: disconnect()
            result['reconnects_with_all_models']=10
            expect(watch.locator('#events b').filter(has_text='Hình đã trở lại')).to_have_count(10)
            headers={k:v for k,v in last_headers.items() if k in ('x-monitor-role','x-monitor-call','x-monitor-client','authorization')}
            headers['content-type']='application/octet-stream'
            statuses={}
            for label,overrides,body in (
                ('wrong_key',{'authorization':'Bearer invalid'},b''),
                ('source_role',{'authorization':'Bearer '+keys['source'],'x-monitor-role':'source'},b''),
                ('old_call',{'x-monitor-call':str(uuid.uuid4())},b''),
                ('short_input',{},b'\0'),
                ('over_limit',{},bytes(64001))):
                response=ctx.request.post(base+'/api/beats',headers={**headers,**overrides},data=body)
                statuses[label]=response.status
            assert statuses==dict(wrong_key=401,source_role=403,old_call=409,short_input=400,over_limit=413),statuses
            result['request_checks']=statuses
            # This test owns the isolated server. Terminate only its native child, then require a new PID.
            query=f'Get-CimInstance Win32_Process -Filter "ParentProcessId={server.pid} AND Name=\'kobi-beats.exe\'"'
            pid=int(subprocess.check_output(['powershell','-NoProfile','-Command',
                query+' | Select-Object -ExpandProperty ProcessId']).strip())
            subprocess.run(['powershell','-NoProfile','-Command',
                query+f' | Where-Object ProcessId -eq {pid} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -ErrorAction Stop }}'],check=True)
            with watch.expect_response(lambda r:r.url.endswith('/api/beats') and r.ok,timeout=14000):
                watch.wait_for_timeout(100)
            newpid=int(subprocess.check_output(['powershell','-NoProfile','-Command',
                query+' | Select-Object -ExpandProperty ProcessId']).strip())
            assert pid!=newpid
            result['restarted_native_worker']=True
            watch.locator('#analyze-audio').click()
            expect(watch.locator('#analyze-audio')).to_have_attribute('aria-pressed','false')
            disconnect()
            calls.clear()
            connect()
            watch.wait_for_timeout(3000)
            assert not set(calls).intersection({'cry','beats'})
            result['manual_pause_survives_reconnect']=True
            server.terminate()
            server.wait(timeout=10)
            expect(watch.locator('#state')).to_have_attribute('data-state','unavailable',timeout=10000)
            calls.clear()
            server=start_server()
            browser_check.wait_for_server(base,server,ssl.create_default_context(cafile=str(cert)))
            expect(watch.locator('#state')).to_have_attribute('data-state','live',timeout=20000)
            with watch.expect_response(lambda r:r.url.endswith('/api/face') and r.ok,timeout=10000):
                expect(watch.locator('#analyze-audio')).to_have_attribute('aria-pressed','false')
            assert not set(calls).intersection({'cry','beats'})
            result['server_restart_without_user_action']=True
            def interrupt_camera():
                return source.evaluate("""() => {
                  const t=document.querySelector('#video').srcObject.getVideoTracks()[0];
                  t.stop(); t.dispatchEvent(new Event('ended')); return t.id;
                }""")
            counter="""async () => Array.from((await currentRTC.getStats()).values())
                .find(r=>r.type==='inbound-rtp' && r.kind==='video')?.framesDecoded ?? 0"""
            decoded=watch.evaluate(counter)
            interrupted=interrupt_camera()
            source.wait_for_function("""old => {
                const t=document.querySelector('#video').srcObject?.getVideoTracks()[0];
                return t && t.id!==old && t.readyState==='live';
            }""",arg=interrupted,timeout=15000)
            watch.wait_for_function('async n=> await (' + counter + ')() > n + 8',arg=decoded,timeout=10000)
            with watch.expect_response(lambda r:r.url.endswith('/api/pose') and r.ok,timeout=10000):
                expect(watch.locator('#state')).to_have_attribute('data-state','live')
            interrupt_camera()
            expect(source.locator('#connect')).to_be_enabled(timeout=10000)
            expect(source.locator('#problem')).to_contain_text('Camera đã dừng')
            expect(watch.locator('#state')).to_have_attribute('data-state','unavailable')
            result['ended_camera_reacquired_once']=True
            sender.close()
            browser.close()
            output.write_text(json.dumps(result,indent=2))
            print(result)
        except Exception:
            for name,p in [('watch',watch),('source',source)]:
                if p is None or p.is_closed(): continue
                print(name,ascii(p.evaluate("""async () => {
                  const v=document.querySelector('#video');
                  const stats=window.currentRTC?Array.from((await currentRTC.getStats()).values()):[];
                  return {state:document.querySelector('#state').dataset.state,
                    audio:document.querySelector('#audio-state').textContent,
                    problem:document.querySelector('#problem').textContent,clock:window.auditAudio?.state,
                    tracks:v.srcObject?.getTracks().map(t=>[t.kind,t.readyState,t.muted]),
                    rtp:stats.filter(r=>['inbound-rtp','outbound-rtp'].includes(r.type)).map(r=>[r.kind,r.packetsSent??r.packetsReceived]),
                    calls:performance.getEntriesByType('resource').slice(-20).map(r=>[r.name.split('/').pop(),r.responseStatus])};
                }""")),flush=True)
            raise
        finally:
            server.terminate()
            server.wait(timeout=10)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    check(args.package.resolve(),args.out)
