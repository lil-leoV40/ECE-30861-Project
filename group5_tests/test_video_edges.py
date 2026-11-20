"""Boundary, malformed-media, capacity and restart regressions.

Disk exhaustion is injected at write boundaries; tests never fill the host disk.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import errno
from fractions import Fraction
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from threading import Event
import time
from uuid import uuid4
import wave

import numpy as np
import pytest

from watermark_service import video_watermark as video

needs_ffmpeg = pytest.mark.skipif(not all(shutil.which(t) for t in ('ffmpeg','ffprobe')), reason='Requires FFmpeg')
needs_audio = pytest.mark.skipif(not shutil.which('audiowmark'), reason='Requires audiowmark; run in Docker')


def command(args):
    return subprocess.run(['ffmpeg','-nostdin','-v','error','-threads','1','-filter_threads','1',*args],
                          capture_output=True,check=True,timeout=30)


def clip(path, *, frames=10, rate='10', codec='libx264', sound_seconds=None):
    if sound_seconds is not None:
        visual=clip(path.with_name(path.stem+'-visual.mp4'),frames=frames,rate=rate,codec=codec)
        command(['-i',str(visual),'-f','lavfi','-i','sine=frequency=440:sample_rate=44100',
                 '-t',str(sound_seconds),'-c:v','copy','-c:a','aac',str(path)])
        return path
    args=['-f','lavfi','-i',f'testsrc2=size=256x144:rate={rate}']
    if sound_seconds is not None:
        args+=['-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t',str(sound_seconds),'-c:a','aac']
    if codec=='libx265': args+=['-x265-params','pools=none:frame-threads=1']
    args+=['-frames:v',str(frames),'-c:v',codec,'-video_track_timescale',str(Fraction(rate).numerator),'-pix_fmt','yuv420p',str(path)]
    command(args)
    return path


@needs_ffmpeg
@pytest.mark.parametrize('milliseconds,accepted', [(29999,True),(30000,True),(30001,False)])
def test_real_duration_immediately_around_30_seconds(tmp_path,milliseconds,accepted):
    source=clip(tmp_path/'source.mp4',frames=900,rate=f'900000/{milliseconds}')
    if accepted:
        info=video.inspect_video(source)
        assert abs(info['duration']-milliseconds/1000)<.00001
        assert video.embed_video(source,tmp_path/'marked.mp4','generated',[1])['detected']
    else:
        with pytest.raises(ValueError,match='30 seconds'):
            video.inspect_video(source)


@needs_ffmpeg
@pytest.mark.parametrize('rate,accepted',[('59999/1000',True),('60',True),('60001/1000',False)])
def test_real_fps_immediately_around_60(tmp_path,rate,accepted):
    source=clip(tmp_path/'source.mp4',frames=1,rate=rate)
    if accepted:
        assert video.embed_video(source,tmp_path/'marked.mp4','edited',[1])['detected']
    else:
        with pytest.raises(ValueError,match='60 frames'):
            video.inspect_video(source)


@needs_ffmpeg
@needs_audio
@pytest.mark.parametrize('milliseconds,required',[(4999,False),(5000,True),(5001,True)])
def test_real_audio_policy_around_five_seconds(tmp_path,milliseconds,required):
    source=clip(tmp_path/'source.mp4',frames=150,rate=f'150000/{milliseconds}',sound_seconds=milliseconds/1000)
    result=video.detect_video(source)
    assert result['audioPresent'] and result['audioRequired'] is required
    assert not result['detected'] and not result['audioDetected']


def pcm_video(tmp_path, amplitude):
    wav=tmp_path/'quiet.wav'
    samples=np.rint(amplitude*np.sin(2*np.pi*440*np.arange(5*44100)/44100)).astype('<i2')
    with wave.open(str(wav),'wb') as output:
        output.setnchannels(1);output.setsampwidth(2);output.setframerate(44100);output.writeframes(samples.tobytes())
    path=tmp_path/'quiet.mp4'
    command(['-f','lavfi','-i','testsrc2=size=256x144:rate=10','-i',str(wav),'-t','5',
             '-c:v','libx264','-c:a','alac',str(path)])
    return path


@needs_ffmpeg
@needs_audio
@pytest.mark.parametrize('amplitude,required',[(0,False),(1,False),(2,True),(10,True)])
def test_near_silence_policy_with_lossless_audio(tmp_path,amplitude,required):
    result=video.detect_video(pcm_video(tmp_path,amplitude))
    assert result['audioRequired'] is required


@needs_ffmpeg
@needs_audio
def test_encoding_cannot_silently_downgrade_required_source_audio(tmp_path):
    source=pcm_video(tmp_path,2)
    assert video.detect_video(source)['audioRequired']
    output=tmp_path/'marked.mp4'
    try:
        result=video.embed_video(source,output,'generated',[1])
    except video.VideoProcessingError:
        assert not output.exists()
    else:
        assert result['audioDetected'], 'A required source track became optional after AAC encoding'


@needs_ffmpeg
@pytest.mark.parametrize('damage',['half-file','broken-sample','missing-header'])
def test_real_damaged_mp4_never_yields_downloadable_success(tmp_path,damage):
    from watermark_service import main
    source=clip(tmp_path/'source.mp4',frames=30)
    content=bytearray(source.read_bytes())
    if damage=='half-file': content=content[:len(content)//2]
    elif damage=='missing-header': content[:min(len(content),256)]=b'\0'*min(len(content),256)
    else:
        offset=content.index(b'mdat')+4
        content[offset:offset+200]=b'\xff'*200
    bad=tmp_path/'bad.mp4';bad.write_bytes(content)
    output=tmp_path/'output.mp4'
    with pytest.raises((ValueError,video.VideoProcessingError)):
        video.embed_video(bad,output,'generated',[1])
    assert not output.exists()


@needs_ffmpeg
@pytest.mark.parametrize('codec',['mpeg4','libx264','libx265'])
def test_alternative_mp4_video_codecs(tmp_path,codec):
    source=clip(tmp_path/'source.mp4',codec=codec)
    assert video.embed_video(source,tmp_path/'marked.mp4','both',[3,5])['detected']


@pytest.fixture
def api(tmp_path,monkeypatch):
    from watermark_service import main,job_store
    monkeypatch.setattr(job_store,'DB_PATH',tmp_path/'jobs.db');job_store.init_db()
    for attr in ('UPLOAD_FOLDER','OUTPUT_FOLDER'):
        path=tmp_path/attr;path.mkdir();monkeypatch.setattr(main,attr,path)
    pool=ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(main,'executor',pool)
    yield main,job_store
    pool.shutdown(wait=True,cancel_futures=True)


def post(main,data=b'video'):
    with main.app.test_client() as client:
        return client.post('/watermark-jobs',data={'file':(BytesIO(data),'test.mp4'),
                   'ai_status':'generated','ai_tools':'openai'})


def wait_job(main,identifier):
    deadline=time.monotonic()+10
    while time.monotonic()<deadline:
        job=main.get_job_record(identifier)['job']
        if job['status'] in ('completed','failed'): return job
        time.sleep(.01)
    pytest.fail('Job did not finish')


def test_concurrent_uploads_respect_queue_capacity(api,monkeypatch):
    main,store=api
    monkeypatch.setattr(main,'validate_video_upload',lambda f:None)
    gate=Event()
    def hold(*args):
        gate.wait(8)
        raise video.VideoProcessingError('Injected failure after queue-capacity check')
    monkeypatch.setattr(main,'embed_video',hold)
    try:
        with ThreadPoolExecutor(max_workers=12) as clients:
            responses=list(clients.map(lambda _:post(main),range(12)))
        assert sum(r.status_code==202 for r in responses)==5
        assert sum(r.status_code==429 for r in responses)==7
        assert len(list(main.UPLOAD_FOLDER.iterdir()))==5
        assert store.hosted_capacity_reached()
    finally: gate.set()
    for response in responses:
        if response.status_code==202:
            assert wait_job(main,response.json['id'])['status']=='failed'
    assert not list(main.UPLOAD_FOLDER.iterdir())
    assert not list(main.OUTPUT_FOLDER.iterdir())


def test_total_record_capacity_returns_429_without_saving_upload(api,monkeypatch):
    main,store=api
    monkeypatch.setattr(main,'validate_video_upload',lambda f:None)
    for _ in range(100):
        identifier=str(uuid4())
        store.insert_job(dict(id=identifier,status='completed',mediaKind='video',
                 createdAt=datetime.now(timezone.utc).isoformat()),identifier+'.mp4')
    assert post(main).status_code==429
    assert not list(main.UPLOAD_FOLDER.iterdir())


@pytest.mark.parametrize('stage',['upload','processing','database'])
def test_disk_full_failure_has_no_download_or_partial_files(api,monkeypatch,stage):
    main,store=api
    monkeypatch.setattr(main,'validate_video_upload',lambda f:None)
    def full(*args,**kwargs):
        raise OSError(errno.ENOSPC,'Injected disk full')
    if stage=='upload':
        from werkzeug.datastructures import FileStorage
        def save_partial(self,destination,*args,**kwargs):
            Path(destination).write_bytes(b'partial');full()
        monkeypatch.setattr(FileStorage,'save',save_partial)
    elif stage=='database':
        import sqlite3
        def db_full(*args): raise sqlite3.OperationalError('database or disk is full')
        monkeypatch.setattr(main,'insert_job',db_full)
    else:
        def processing(input_path,output_path,*args):
            Path(output_path).write_bytes(b'partial');full()
        monkeypatch.setattr(main,'embed_video',processing)
    response=post(main)
    if stage=='processing':
        assert response.status_code==202
        identifier=response.json['id']
        assert wait_job(main,identifier)['status']=='failed'
        assert main.app.test_client().get('/watermark-jobs/'+identifier+'/result').status_code==409
    else: assert response.status_code==500
    assert not list(main.UPLOAD_FOLDER.iterdir())
    assert not list(main.OUTPUT_FOLDER.iterdir())


@pytest.mark.parametrize('stop', ['kill', 'terminate'])
def test_abrupt_worker_kill_and_restart_recovers_job_and_removes_partials(tmp_path, stop):
    # Isolated subprocess and database; never signals the user's running server.
    directory=tmp_path/'system';directory.mkdir()
    marker=tmp_path/'started'
    identifier=str(uuid4())
    script='''
from pathlib import Path
import time
from datetime import datetime,timezone
from watermark_service import main,job_store
identifier=__import__('sys').argv[1]
source=main.UPLOAD_FOLDER/(identifier+'_input.mp4');source.write_bytes(b'input')
output=main.OUTPUT_FOLDER/(identifier+'_watermark.mp4')
job_store.insert_job(dict(id=identifier,status='queued',mediaKind='video',createdAt=datetime.now(timezone.utc).isoformat()),output.name)
def blocked(*args):
    output.write_bytes(b'partial')
    scratch=main.OUTPUT_FOLDER/('.'+output.stem+'-scratch');scratch.mkdir();(scratch/'partial.raw').write_bytes(b'work')
    Path(__import__('sys').argv[2]).write_text('started')
    time.sleep(60)
main.embed_video=blocked
main.process_image_job(identifier,source,output,'generated',[1])
'''
    env={**os.environ,'DATA_DIR':str(directory),'TESTER_DB_PATH':str(tmp_path/'tester.db')}
    process=subprocess.Popen([sys.executable,'-c',script,identifier,str(marker)],env=env)
    try:
        deadline=time.monotonic()+15
        while not marker.exists() and time.monotonic()<deadline:
            assert process.poll() is None
            time.sleep(.05)
        assert marker.exists()
        getattr(process,stop)();process.wait(timeout=5)
    finally:
        if process.poll() is None: process.kill();process.wait()
    check='''
import json
from watermark_service import main,job_store
identifier=__import__('sys').argv[1]
record=job_store.get_job_record(identifier)
print(json.dumps(dict(status=record['job']['status'],error=record['job'].get('error'),
 uploads=list(p.name for p in main.UPLOAD_FOLDER.iterdir()),outputs=list(p.name for p in main.OUTPUT_FOLDER.iterdir()),
 download=main.app.test_client().get('/watermark-jobs/'+identifier+'/result').status_code)))
'''
    response=subprocess.run([sys.executable,'-c',check,identifier],env=env,capture_output=True,text=True,check=True,timeout=15)
    result=json.loads(response.stdout.splitlines()[-1])
    assert result['status']=='failed' and 'restart' in result['error']
    assert result['download']==409
    assert result['uploads']==[] and result['outputs']==[]


@needs_ffmpeg
def test_required_source_audio_cannot_be_bypassed_by_output_classification(tmp_path,monkeypatch):
    source=pcm_video(tmp_path,10)
    expected=video.PayloadCodec().decode(video.PayloadCodec().encode_survey('generated',['openai']))
    monkeypatch.setattr(video,'detect_video',lambda *args:dict(detected=True,visualDetected=True,
                 audioDetected=False,audioRequired=False,decoded=expected))
    output=tmp_path/'marked.mp4'
    with pytest.raises(video.VideoProcessingError,match='verification'):
        video.embed_video(source,output,'generated',[1])
    assert not output.exists()


@needs_ffmpeg
def test_worker_timeout_cleans_scratch_and_blocks_download(api,tmp_path,monkeypatch):
    main,store=api
    source=clip(tmp_path/'source.mp4')
    monkeypatch.setattr(video,'PROCESSING_SECONDS',1)
    monkeypatch.setattr(video,'decoder',lambda path:[sys.executable,'-c','import time; time.sleep(20)'])
    response=post(main,source.read_bytes())
    assert response.status_code==202
    identifier=response.json['id']
    assert wait_job(main,identifier)['status']=='failed'
    assert main.app.test_client().get('/watermark-jobs/'+identifier+'/result').status_code==409
    assert not list(main.UPLOAD_FOLDER.iterdir()) and not list(main.OUTPUT_FOLDER.iterdir())


@needs_ffmpeg
def test_output_size_limit_never_exposes_partial_result(api,tmp_path,monkeypatch):
    main,store=api
    source=clip(tmp_path/'source.mp4')
    monkeypatch.setattr(video,'MAX_OUTPUT_BYTES',1000)
    response=post(main,source.read_bytes())
    assert response.status_code==202
    identifier=response.json['id']
    assert wait_job(main,identifier)['status']=='failed'
    assert main.app.test_client().get('/watermark-jobs/'+identifier+'/result').status_code==409
    assert not list(main.UPLOAD_FOLDER.iterdir()) and not list(main.OUTPUT_FOLDER.iterdir())


@pytest.mark.parametrize('size,status', [(99999999,202),(100000000,202),(100000001,413)])
def test_video_upload_size_boundaries(api,monkeypatch,size,status):
    main,store=api
    monkeypatch.setattr(main,'validate_video_upload',lambda f:None)
    monkeypatch.setattr(main,'get_file_size',lambda f:size)
    def failed(*args): raise video.VideoProcessingError('Injected after acceptance')
    monkeypatch.setattr(main,'embed_video',failed)
    response=post(main)
    assert response.status_code==status
    if status==202: assert wait_job(main,response.json['id'])['status']=='failed'
    assert not list(main.UPLOAD_FOLDER.iterdir()) and not list(main.OUTPUT_FOLDER.iterdir())


@needs_ffmpeg
@pytest.mark.parametrize('kind',['rotation','multiple-audio','audio-only','variable-rate'])
def test_unsupported_media_structure_has_clear_validation_error(tmp_path,kind):
    source=clip(tmp_path/'source.mp4',frames=20,rate='20')
    bad=tmp_path/'unsupported.mp4'
    if kind=='rotation':
        command(['-i',str(source),'-c','copy','-metadata:s:v:0','rotate=90',str(bad)])
    elif kind=='multiple-audio':
        command(['-i',str(source),'-f','lavfi','-i','sine=frequency=440',
                 '-map','0:v','-map','1:a','-map','1:a','-t','1','-c:v','copy','-c:a','aac',str(bad)])
    elif kind=='audio-only':
        command(['-f','lavfi','-i','sine=frequency=440','-t','1','-c:a','aac',str(bad)])
    else:
        command(['-i',str(source),'-vf',"select='not(eq(n,5))'",'-fps_mode','vfr','-c:v','libx264',str(bad)])
    with pytest.raises(ValueError): video.inspect_video(bad)


def test_restart_recovery_preserves_completed_jobs_and_fails_queued(api):
    main,store=api
    ids={kind:str(uuid4()) for kind in ('completed','queued')}
    for kind,identifier in ids.items():
        name=identifier+'_watermark.mp4'
        store.insert_job(dict(id=identifier,status=kind,mediaKind='video',createdAt=datetime.now(timezone.utc).isoformat()),name)
        (main.OUTPUT_FOLDER/name).write_bytes(kind.encode())
        if kind=='queued': (main.UPLOAD_FOLDER/(identifier+'_input.mp4')).write_bytes(b'input')
    assert main.recover_interrupted_jobs()==1
    assert store.get_job_record(ids['completed'])['job']['status']=='completed'
    assert (main.OUTPUT_FOLDER/(ids['completed']+'_watermark.mp4')).read_bytes()==b'completed'
    assert store.get_job_record(ids['queued'])['job']['status']=='failed'
    assert not list(main.UPLOAD_FOLDER.iterdir())
    assert len(list(main.OUTPUT_FOLDER.iterdir()))==1


@needs_ffmpeg
def test_real_100mb_mp4_acceptance_and_one_byte_over_rejection(api,tmp_path):
    import struct
    main,store=api
    source=clip(tmp_path/'padded.mp4')
    # A legal unused MP4 free box changes byte size without changing media.
    padding=100_000_000-source.stat().st_size
    assert padding>=8
    with source.open('ab') as stream:
        stream.write(struct.pack('>I4s',padding,b'free'))
        remaining=padding-8
        while remaining:
            chunk=min(remaining,1_000_000);stream.write(b'\0'*chunk);remaining-=chunk
    assert source.stat().st_size==100_000_000
    with source.open('rb') as stream:
        response=main.app.test_client().post('/watermark-jobs',data={
            'file':(stream,'large.mp4'),'ai_status':'generated','ai_tools':'openai'})
    assert response.status_code==202
    assert wait_job(main,response.json['id'])['status']=='completed'
    with source.open('ab') as stream: stream.write(b'x')
    with source.open('rb') as stream:
        response=main.app.test_client().post('/watermark-jobs',data={
            'file':(stream,'large.mp4'),'ai_status':'generated','ai_tools':'openai'})
    assert response.status_code==413
    assert not list(main.UPLOAD_FOLDER.iterdir())


@needs_ffmpeg
@pytest.mark.parametrize('portrait',[True,False])
def test_portrait_and_scene_change_visual_recovery(tmp_path,portrait):
    width,height,seconds=(144,256,.25) if portrait else (640,480,1)
    rate=60 if portrait else 30
    source=tmp_path/'stress.mp4';output=tmp_path/'marked.mp4'
    args=['-f','lavfi','-i',f'testsrc2=size={width}x{height}:rate={rate}',
          '-t',str(seconds),'-c:v','libx264','-threads','1','-preset','ultrafast',
          '-b:v','10M','-maxrate','10M','-bufsize','20M','-pix_fmt','yuv420p']
    if not portrait: args+=['-vf',r'negate=enable=gte(t\,0.5)']
    command(args+[str(source)])
    assert not video.detect_video(source)['detected']
    assert video.embed_video(source,output,'generated',[1])['detected']


def test_temporal_recovery_requires_valid_ecc_crc_and_rejects_conflicts():
    codec=video.PayloadCodec()
    payload=codec.encode_survey('generated',['openai'])
    samples=[]
    for i in range(5):
        damaged=bytearray(payload)
        for offset in (i,i+5,(i+9)%len(payload)): damaged[offset]^=255
        with pytest.raises(ValueError): codec.decode(bytes(damaged))
        samples.append(np.unpackbits(np.frombuffer(damaged,np.uint8)))
    decoded,matching,temporal=video.recover_visual_samples(samples,codec)
    assert decoded==codec.decode(payload) and matching==0 and temporal
    zeros=[np.zeros(len(payload)*8,dtype=np.uint8)]*5
    assert video.recover_visual_samples(zeros,codec)[0] is None
    first=np.unpackbits(np.frombuffer(payload,np.uint8))
    other=np.unpackbits(np.frombuffer(codec.encode_survey('edited',['firefly']),np.uint8))
    assert video.recover_visual_samples([first,other],codec)[0] is None
