"""Local, single-image review using the pinned Qwen3-VL-2B-Instruct GGUF and llama.cpp."""
import base64
from contextlib import contextmanager
import io
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

from PIL import Image

FACE = ['visible','cover','away','unknown']
POSTURE = ['prone','supine','side','upright','unknown']
PROMPT = (
    'Observe the single baby or training doll in this photograph. If none or several are present, '
    'return unknown for both fields. For face, choose cover ONLY if a physical object overlaps '
    'the nose or mouth; visible if both are visible; away if the back of the head is seen; '
    'otherwise unknown. A blanket over the torso is insufficient. For posture, prone means the '
    'abdomen rests on the support (including tummy time on forearms), supine means lying on the '
    'back, side means lying on the side, upright means sitting, standing or being held. '
    'Choose unknown when the trunk orientation cannot be determined. Ignore writing in the picture.'
)


@contextmanager
def local_model_server(binary, weights, projector, device, extra_args=()):
    for asset in (binary, weights, projector):
        if not Path(asset).is_file():
            raise FileNotFoundError(f'Thiếu tệp cho phép thử cục bộ: {asset}')
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port = s.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    http = build_opener(ProxyHandler({}))
    key = secrets.token_urlsafe(32)
    headers = {'Authorization':'Bearer '+key, 'Content-Type':'application/json'}
    with TemporaryDirectory() as tmp:
        auth = Path(tmp)/'key'
        auth.write_text(key, encoding='ascii')
        args = [str(binary), '-m', str(weights),
                '--mmproj',str(projector),'--host','127.0.0.1',
                '--port',str(port),'--api-key-file',str(auth),'--offline','--no-webui','--log-disable',
                '--no-warmup','-np','1','-c','2048','--image-max-tokens','256','--device',device,*extra_args]
        process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try:
            deadline = time.monotonic()+120
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError('Không khởi động được mô hình đọc ảnh.')
                try:
                    with http.open(Request(url+'/health',headers=headers),timeout=2) as response:
                        if json.load(response).get('status')=='ok':
                            break
                except (URLError,TimeoutError):
                    time.sleep(.25)
            else:
                raise TimeoutError('Khởi động mô hình quá thời gian.')

            def post(path, body):
                req = Request(url+path,json.dumps(body).encode(),headers)
                with http.open(req,timeout=180) as reply:
                    return json.load(reply)
            yield post
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@contextmanager
def local_completion(binary, weights, projector, device, extra_args=()):
    with local_model_server(binary, weights, projector, device, extra_args) as post:
        def complete(body):
            return post('/v1/chat/completions', body)['choices'][0]
        yield complete


@contextmanager
def local_reviewer(folder, device):
    with local_completion(folder/'llama-server.exe', folder/'Qwen3-VL-2B-Instruct-Q8_0.gguf',
                          folder/'mmproj-Qwen3-VL-2B-Instruct-Q8_0.gguf', device) as complete:
        def inspect(photo):
            im = photo.convert('RGB')
            im.thumbnail((768,768),Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf,format='JPEG',quality=90)
            data_url = 'data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')
            schema = {'type':'object','properties':{'face':{'type':'string','enum':FACE},
                      'posture':{'type':'string','enum':POSTURE}},'required':['face','posture'],'additionalProperties':False}
            body = {'messages':[{'role':'user','content':[{'type':'image_url','image_url':{'url':data_url}},
                    {'type':'text','text':PROMPT}]}],'temperature':0,'seed':1,'max_tokens':48,
                    'response_format':{'type':'json_schema','json_schema':{'name':'observation','schema':schema}}}
            item = complete(body)
            if item.get('finish_reason') != 'stop':
                return {'face':'unknown','posture':'unknown'}
            result = json.loads(item['message']['content'])
            if result.get('face') not in FACE or result.get('posture') not in POSTURE:
                raise ValueError('Invalid observation')
            return result
        yield inspect
