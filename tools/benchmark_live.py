"""Replay annotated, local recordings through KoBi's source and viewer over real WebRTC."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import secrets
import ssl
import statistics
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

helpers = importlib.util.spec_from_file_location('browser_check', Path(__file__).with_name('browser-check.py'))
browser_check = importlib.util.module_from_spec(helpers)
helpers.loader.exec_module(browser_check)

# Only the camera/microphone acquisition is substituted. Frames and audio then pass
# through the production sender, encoder, ICE connection, receiver and all four workers.
SOURCE = """({width,height,fps}) => {
  const canvas = document.createElement('canvas');
  canvas.width = width; canvas.height = height;
  const ctx = canvas.getContext('2d'), clip = document.createElement('video');
  const file = document.createElement('input'); file.type = 'file'; file.id = 'bench-file';
  document.body.append(file);
  const audio = new AudioContext({sampleRate:48000,sinkId:{type:'none'}}), tap = audio.createMediaStreamDestination();
  audio.createMediaElementSource(clip).connect(tap);
  const feed = canvas.captureStream(fps);
  let previous;
  const draw = () => {
    ctx.fillStyle = '#202020'; ctx.fillRect(0,0,width,height);
    if (clip.readyState >= 2 && !clip.ended) {
      const k = Math.min(width/clip.videoWidth,height/clip.videoHeight);
      const w = clip.videoWidth*k, h = clip.videoHeight*k;
      ctx.drawImage(clip,(width-w)/2,(height-h)/2,w,h);
    }
  };
  draw(); setInterval(draw, 1000/fps);
  navigator.mediaDevices.getUserMedia = async ({audio: withAudio}) => {
    await audio.resume();
    const tracks = [feed.getVideoTracks()[0].clone()];
    if (withAudio) tracks.push(tap.stream.getAudioTracks()[0].clone());
    return new MediaStream(tracks);
  };
  window.playRecording = async () => {
    if (previous) URL.revokeObjectURL(previous);
    previous = URL.createObjectURL(file.files[0]);
    clip.src = previous;
    const stalls=[];
    clip.onwaiting=clip.onstalled=event=>stalls.push([event.type,clip.currentTime]);
    const ended = new Promise((resolve,reject) => {
      clip.onended = () => resolve(performance.timeOrigin + performance.now());
      clip.onerror = () => reject(Error('decode failed'));
    });
    await clip.play();
    const start = performance.timeOrigin + performance.now() - 1000*clip.currentTime;
    const end=await ended, q=clip.getVideoPlaybackQuality();
    return {start, end, duration:clip.duration, stalls, dropped:q.droppedVideoFrames};
  };
}"""
WATCH = """() => {
  window.alertsSeen = [];
  const toast=document.querySelector('#toast');
  new MutationObserver(() => {
    if (!toast.hidden && toast.textContent === 'Tín hiệu khóc lặp lại')
      window.alertsSeen.push(performance.timeOrigin + performance.now());
  }).observe(toast,{childList:true});
}"""

def exercise(package, folders, output, limit, address='127.0.0.1', ids=None, camera_720p=False):
    keys={r:secrets.token_urlsafe(32) for r in ('source','watch')}
    selected=[]
    for folder in folders:
        rows=json.loads((folder/'manifest.json').read_bytes())
        selected.extend((folder,r) for r in rows)
    if ids:
        selected=[(folder,row) for folder,row in selected if row['id'] in ids]
    if limit:
        selected=selected[:limit]
    results=[]
    with TemporaryDirectory() as tmp, sync_playwright() as driver:
        cert,key=browser_check.certificate(Path(tmp), address)
        port=browser_check.local_port()
        base=f'https://{address}:{port}'
        viewer_url=base if address=='127.0.0.1' else f'http://127.0.0.1:{port}'
        env={k:v for k,v in os.environ.items() if not k.startswith('BABY_')}
        env.update(PORT=str(port),BABY_LAN_HOST=address,BABY_TLS_CERT=str(cert),BABY_TLS_KEY=str(key),
                   BABY_SOURCE_KEY=keys['source'],BABY_WATCH_KEY=keys['watch'])
        server=subprocess.Popen([package/'runtime/node.exe','server.mjs'],cwd=package,env=env,
                                creationflags=subprocess.CREATE_NO_WINDOW,stdout=subprocess.DEVNULL)
        try:
            browser_check.wait_for_server(base,server,ssl.create_default_context(cafile=str(cert)))
            options=dict(channel='chrome',args=[*browser_check.LOOPBACK_ARGS,
                '--disable-background-timer-throttling','--disable-renderer-backgrounding'])
            browser=driver.chromium.launch(**options)
            sender=driver.chromium.launch(channel='chrome',args=[*options['args'],'--autoplay-policy=no-user-gesture-required'])
            context=browser.new_context(ignore_https_errors=True)
            source=sender.new_page(ignore_https_errors=True)
            source.goto(base+'/capture')
            capture={'width':1280,'height':720,'fps':20} if camera_720p else {'width':640,'height':360,'fps':24}
            source.evaluate(SOURCE,capture)
            source.locator('#microphone').check()
            source.locator('#key').fill(keys['source'])
            source.locator('#connect').click()
            expect(source.locator('#disconnect')).to_be_enabled()
            errors=[]
            for folder,row in selected:
                path=folder/'clips'/row.get('file',row['id']+'.mp4')
                assert hashlib.sha256(path.read_bytes()).hexdigest()==row['sha256']
                watch=context.new_page()
                watch.on('pageerror',lambda error:errors.append(str(error)))
                watch.goto(viewer_url)
                watch.evaluate(WATCH)
                if 'expected_faces' in row:
                    watch.evaluate("""() => {
                      window.faceCounts=[]; const original=window.fetch.bind(window);
                      window.fetch=async (...args)=>{
                        const r=await original(...args);
                        if(args[0]==='/api/face' && r.ok){
                          const boxes=(await r.clone().json()).boxes;
                          faceCounts.push([performance.timeOrigin+performance.now(),boxes.length]);
                        }
                        return r;
                      };
                    }""")
                watch.evaluate('localStorage.clear()')
                if viewer_url==base:
                    watch.locator('#key').fill(keys['watch'])
                else:
                    expect(watch.locator('#key')).to_be_hidden()
                watch.locator('#connect').click()
                expect(watch.locator('#state')).to_have_attribute('data-state','live',timeout=18000)
                expect(watch.locator('#analyze-audio')).to_have_attribute('aria-pressed','true',timeout=8000)
                if not results:
                    expect(watch.locator('#quality')).to_be_visible(timeout=5000)
                watch.evaluate('performance.setResourceTimingBufferSize(24000); performance.clearResourceTimings()')
                source.locator('#bench-file').set_input_files(path)
                timeline=source.evaluate('playRecording()')
                watch.wait_for_timeout(2300)
                raw=watch.evaluate("""() => ({alerts:alertsSeen, journal:JSON.parse(localStorage.getItem('canh-noi-events-v1')||'[]'),
                    calls:performance.getEntriesByType('resource').filter(e=>/\\/api\\/(cry|beats|pose|face)$/.test(e.name))
                      .map(e=>[e.name.split('/').pop(),e.responseStatus,e.duration,performance.timeOrigin+e.responseEnd]),
                    size:[document.querySelector('#video').videoWidth,document.querySelector('#video').videoHeight],
                    decoded:document.querySelector('#codec').textContent, state:document.querySelector('#state').dataset.state})""")
                start=timeline['start']
                elapsed=(timeline['end']-start)/1000
                calls={kind:sum(k==kind and status==200 for k,status,_,_ in raw['calls']) for kind in ('cry','beats','pose','face')}
                journal=[r['kind'] for r in raw['journal'] if r['at']>=start]
                result=dict(id=row['id'],sha256=row['sha256'],label=row['label'],corpus=folder.name,start=row.get('start'),end=row.get('end'),
                    duration=timeline['duration'],elapsed=elapsed,alerts_s=[round((t-start)/1000,3) for t in raw['alerts']],
                    journal=journal,source_stalls=timeline['stalls'],source_dropped_frames=timeline['dropped'],
                    calls=calls, http_errors=[(k,s) for k,s,_,_ in raw['calls'] if s>=400],decoded=raw['decoded'],
                    capture=capture,received_size=raw['size'],
                    realtime=abs(elapsed-timeline['duration'])<=1 and raw['state']=='live' and 'lost' not in journal and not errors,
                    page_errors=errors[:],viewer='pc-loopback' if base!=viewer_url else 'https',
                    dark_source_checked=not results)
                if elapsed >= 59:
                    result['full_minutes']=[{kind:sum(k==kind and s==200 and minute*60<=(ts-start)/1000<(minute+1)*60
                                                  for k,s,_,ts in raw['calls']) for kind in calls}
                                            for minute in range(int((elapsed+0.15)//60))]
                if 'expected_faces' in row:
                    samples=[n for ts,n in watch.evaluate('faceCounts') if start+700<=ts<=timeline['end']]
                    result['face_samples']=len(samples)
                    result['face_count_matches']=samples.count(row['expected_faces'])
                    result['expected_faces']=row['expected_faces']
                    result['visual_passed']=len(samples)>=2 and 2*result['face_count_matches']>len(samples)
                result['response_ms']={}
                for kind in calls:
                    times=[ms for k,s,ms,_ in raw['calls'] if k==kind and s==200]
                    if len(times)>=2:
                        result['response_ms'][kind]={'median':round(statistics.median(times),1),
                            'p95':round(statistics.quantiles(times,n=100,method='inclusive')[94],1)}
                results.append(result)
                output.write_text(json.dumps(results,indent=2),encoding='utf8')
                print(len(results),row['id'],round(elapsed,2),result['realtime'],result['alerts_s'],calls,flush=True)
                errors.clear()
                watch.locator('#disconnect').click()
                expect(watch.locator('#connect')).to_be_enabled()
                watch.close()
            source.locator('#disconnect').click()
            sender.close()
            browser.close()
            if any(not r['realtime'] or r['http_errors'] or not all(r['calls'].values())
                   or not r.get('visual_passed',True) for r in results):
                raise ValueError('Replay interrupted; examine per-file results')
        finally:
            server.terminate()
            server.wait(timeout=10)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package',type=Path)
    parser.add_argument('folders',type=Path,nargs='+')
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--limit',type=int)
    parser.add_argument('--lan-ip',default='127.0.0.1')
    parser.add_argument('--camera-720p',action='store_true',help='Use the native iOS camera target of 1280 x 720 at 20 fps')
    parser.add_argument('--ids',nargs='+')
    parser.add_argument('--retry-from',type=Path,help='Repeat every missing, stalled or incomplete recording in a previous run')
    args=parser.parse_args()
    if args.retry_from:
        passed={r['sha256'] for r in json.loads(args.retry_from.read_bytes())
                if r['realtime'] and not r['http_errors'] and all(r['calls'].values()) and r.get('visual_passed',True)}
        args.ids=[r['id'] for folder in args.folders for r in json.loads((folder/'manifest.json').read_bytes())
                  if r['sha256'] not in passed]
        if not args.ids:
            print('Previous replay is complete')
            raise SystemExit(0)
    exercise(args.package.resolve(),args.folders,args.out,args.limit,args.lan_ip,args.ids,args.camera_720p)
