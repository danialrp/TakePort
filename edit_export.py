"""Local editing only. Requests identify existing imports or verified previews by clip ID."""
import contextlib
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
from fractions import Fraction
from xml.etree import ElementTree as ET

import management
import preview_store as store

STATE = Path(__file__).resolve().parent/'state'
DEFAULT = Path.home()/'Movies/iPhone'
RESERVE = 15 * 1024**3


class Issue(Exception):
    pass


def require(ok, message='Invalid edit request. Refresh and try again.'):
    if not ok:
        raise Issue(message)


def tool(name):
    for folder in ('/opt/homebrew/bin', '/usr/local/bin', '/opt/local/bin'):
        path = Path(folder)/name
        if os.access(path, os.X_OK):
            return str(path)
    raise Issue('Install FFmpeg and ffprobe to prepare editing media.')


def read(path, default):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return default


def signature(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode), 'Expected a regular local media file.')
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def check_space(folder, needed=0):
    require(shutil.disk_usage(folder).free >= RESERVE + needed,
            'Free more space on the destination. TakePort reserves 15 GiB.')


def source(state, key):
    require(isinstance(key, str) and store.KEY.fullmatch(key))
    db = state/'history.sqlite'
    if db.is_file():
        with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as conn:
            row = conn.execute('''SELECT filename,bytes,sha256,path FROM imports
                                  JOIN destinations USING(source) WHERE source=?''', (key,)).fetchone()
        if row and Path(row[3]).exists():
            name,size,digest,raw = row
            path = Path(raw)
            require(path.is_absolute() and signature(path)[2] == size and
                    re.fullmatch('[a-f0-9]{64}',digest), 'The Mac import changed. Check History.')
            return path,name,digest
    rows = read(state/'clips.json', [])
    row = next((r for r in rows if r['id']==key),None)
    snapshot = read(state/'preview-cache.json', {})
    entry = snapshot.get('entries',{}).get(key,{})
    message = 'Open Preview and wait for Ready, or import the missing clip first.'
    require(row and entry.get('phase')=='Ready' and snapshot.get('boot')==store.session(state).name, message)
    path = store.ready(state,key,row['path'],row['size'])
    require(path and signature(path)[2]==row['size'],message)
    return path,row['name'],None


def rate_for(stream):
    for k in ('avg_frame_rate','r_frame_rate'):
        try:
            rate = Fraction(stream[k])
            if 1 <= rate <= 240:
                for nominal in (24,30,48,60,120,240):
                    for candidate in (Fraction(nominal),Fraction(nominal*1000,1001)):
                        if abs(rate-candidate) < Fraction(1,100):
                            return candidate
                return rate.limit_denominator(10000)
        except (KeyError,ValueError,ZeroDivisionError):
            pass
    raise Issue('Cannot determine the video frame rate.')


def timecode(text, rate):
    match = re.fullmatch(r'(\d\d):(\d\d):(\d\d)([:;])(\d\d+)',text)
    if not match:
        return 0
    h,m,s,sep,f = match.groups()
    minutes = int(h)*60+int(m)
    frames = (minutes*60+int(s))*round(rate)+int(f)
    if sep == ';' and rate in (Fraction(30000,1001),Fraction(60000,1001)):
        frames -= (minutes-minutes//10)*(round(rate)//15)
    return max(0,frames)


INPUT = ['-protocol_whitelist','file','-format_whitelist','mov,mp4,m4a,3gp,3g2,mj2,mxf']


def probe(path):
    raw = subprocess.check_output([tool('ffprobe'),'-v','error',*INPUT,'-show_streams','-show_format',
                                   '-of','json',str(path)], stderr=subprocess.DEVNULL,timeout=90)
    data = json.loads(raw)
    streams = data['streams']
    video = next((s for s in streams if s['codec_type']=='video' and
                  not s.get('disposition',{}).get('attached_pic')),None)
    require(video,'The source has no readable video track.')
    audio = [s for s in streams if s['codec_type']=='audio']
    w,h = video['width'],video['height']
    rotation = next((s['rotation'] for s in video.get('side_data_list',[]) if 'rotation' in s),0)
    if rotation % 180:
        w,h = h,w
    rate = rate_for(video)
    duration = Fraction(video.get('duration') or data['format']['duration'])
    require(w>0 and h>0 and 0<duration<86400,'Invalid dimensions or clip length.')
    tc = video.get('tags',{}).get('timecode') or data['format'].get('tags',{}).get('timecode','')
    return dict(width=w,height=h,rate=rate,duration=duration,start=timecode(tc,rate),tc=tc,
                codec=video['codec_name'],profile=video.get('profile',''),frames=int(video.get('nb_frames',0)),
                channels=[a['channels'] for a in audio],hz=audio[0]['sample_rate'] if audio else '',
                color=video.get('color_transfer'),video=video['index'])


def bounds(info, review):
    rate = info['rate']
    length = max(1,round(info['duration']*rate))
    first,last = review.get('inMS',0),review.get('outMS')
    require(type(first) is int and 0 <= first < 86400000 and
            (last is None or type(last) is int and first < last <= 86400000))
    start = round(Fraction(first,1000)*rate)
    end = length if last is None else round(Fraction(last,1000)*rate)
    require(0<=start<end<=length,'Trim must span at least one frame inside this clip.')
    return start,end


def validate_review(r):
    require(isinstance(r,dict) and type(r.get('stars',0)) is int and 0<=r.get('stars',0)<=5)
    require(all(type(r.get(k,False)) is bool for k in ('favorite','rejected')) and
            not (r.get('favorite') and r.get('rejected')))
    points,labels = r.get('markers',[]),r.get('labels',{})
    require(isinstance(points,list) and all(type(m) is int and 0<=m<86400000 for m in points))
    require(isinstance(labels,dict) and all(isinstance(v,str) and len(v)<=500 for v in labels.values()))


def clean(text):
    return re.sub(r'[\x00-\x1f\ufffe\uffff]',' ',text)


def seconds(frames,rate):
    return str(Fraction(frames)/rate)+'s'


def document(title, rows):
    root = ET.Element('fcpxml',version='1.10')
    resources = ET.SubElement(root,'resources')
    event = ET.SubElement(root,'event',name=title)
    timeline = rows[0]['info']['rate']
    clips = []
    cursor = 0
    for i,row in enumerate(rows,1):
        info,review = row['info'],row['review']
        fmt,asset = 'f'+str(i),'a'+str(i)
        rate = info['rate']
        first = info['start']
        length = max(1,round(info['duration']*rate))
        start,duration = seconds(first,rate),seconds(length,rate)
        attrs = dict(id=fmt,width=str(info['width']),height=str(info['height']),frameDuration=seconds(1,rate))
        if info['color']=='arib-std-b67':
            attrs['colorSpace']='9-18-9 (Rec. 2020 HLG)'
        elif info['color']=='smpte2084':
            attrs['colorSpace']='9-16-9 (Rec. 2020 PQ)'
        ET.SubElement(resources,'format',attrs)
        name = clean(row['name'])
        meta = dict(id=asset,name=name,format=fmt,start=start,duration=duration,hasVideo='1',videoSources='1')
        if info['channels']:
            meta.update(hasAudio='1',audioSources=str(len(info['channels'])),
                        audioChannels=str(sum(info['channels'])),audioRate=str(info['hz']))
        source = ET.SubElement(resources,'asset',meta)
        ET.SubElement(source,'media-rep',kind='original-media',src=row['media'].as_uri())
        if row.get('proxy'):
            ET.SubElement(source,'media-rep',kind='proxy-media',src=row['proxy'].as_uri())
        span = max(1,round(length*timeline/rate))
        common = dict(name=name,ref=asset,format=fmt,start=start)
        library = ET.SubElement(event,'asset-clip',common,duration=duration)
        edit = ET.Element('asset-clip',common,offset=seconds(cursor,timeline),duration=seconds(span,timeline))
        clips.append(edit)
        cursor += span
        if review.get('favorite') or review.get('rejected'):
            ET.SubElement(library,'rating',value='favorite' if review.get('favorite') else 'reject',
                          start=start,duration=duration)
        if review.get('stars'):
            ET.SubElement(library,'keyword',value=f"TakePort {review['stars']} of 5",start=start,duration=duration)
        for n,point in enumerate(review.get('markers',[]),1):
            # Filter in milliseconds before quantizing. A marker just before Out
            # belongs to the last frame, even when it rounds up to the boundary.
            if (review.get('inMS',0) <= point and
                    (point < review['outMS'] if 'outMS' in review else
                     Fraction(point,1000)*row['rate'] < row['end'])):
                frame = max(row['first'],round(Fraction(point,1000)*row['rate']))
                relative = min(length-1,round((frame-row['first'])*rate/row['rate']))
                label = review.get('labels',{}).get(str(point),'').strip() or f'Marker {n}'
                for target in (library,edit):
                    ET.SubElement(target,'marker',start=seconds(first+relative,rate),
                                  duration=seconds(1,rate),value=clean(label))
    project = ET.SubElement(event,'project',name=title)
    seq = ET.SubElement(project,'sequence',format='f1',duration=seconds(cursor,timeline),tcStart='0s')
    ET.SubElement(seq,'spine').extend(clips)
    ET.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n'+ET.tostring(root,encoding='utf-8')


def encode(src, target, info, first, end, proxy, progress):
    rate = info['rate']
    duration = float((end-first)/rate)
    args = [tool('ffmpeg'),'-nostdin','-v','error','-xerror','-n','-threads','3']
    if first:
        args += ['-ss',str(float(first/rate))]
    args += [*INPUT,'-i',str(src),'-t',str(duration),'-map',f"0:{info['video']}",'-map','0:a?',
             '-map_metadata','-1','-map_chapters','-1','-c:v','prores_ks','-threads:v','4',
             '-profile:v','0' if proxy else '2','-pix_fmt','yuv422p10le','-c:a','pcm_s24le']
    if proxy and re.fullmatch(r'[0-9]{2}:[0-9]{2}:[0-9]{2}[:;][0-9]{2}',info['tc']):
        args += ['-timecode',info['tc']]
    width,height = [max(2,n//4*2) if proxy else (n+1)//2*2 for n in (info['width'],info['height'])]
    # Input seeking on a variable-rate track can leave a gap before its
    # first decoded frame. Align video with the requested audio start.
    args += ['-vf',f'fps={rate}:start_time=0:eof_action=pass,scale={width}:{height}',
             '-progress','pipe:1','-nostats',str(target)]
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True) as proc:
        try:
            for line in proc.stdout:
                if line.startswith('out_time_us=') and line[12:].strip().isdigit():
                    check_space(target.parent)
                    progress(min(1,int(line[12:])/1e6/duration))
            require(proc.wait()==0,'Encoding failed. Check the source and available storage.')
        finally:
            if proc.poll() is None:
                proc.kill()
    actual = probe(target)
    require(actual['codec']=='prores' and actual['profile']==('Proxy' if proxy else 'Standard')
            and actual['frames']==end-first and actual['channels']==info['channels']
            and actual['rate']==rate and actual['width']==width and actual['height']==height
            and (not proxy or actual['start']==info['start']),
            'Output verification failed. Check frame rate, timecode and duration.')
    return actual


def publish(folder, final):
    # The output URLs in the XML already refer to the final name.
    libc = ctypes.CDLL(None,use_errno=True)
    rename_excl = 0x00000004  # Darwin RENAME_EXCL
    require(libc.renamex_np(os.fsencode(folder),os.fsencode(final),rename_excl)==0,
            'Cannot publish this folder. Check the destination or try another name.')


def transfer(path, dest, progress):
    size = path.stat().st_size
    digest = hashlib.sha256()
    with path.open('rb') as src:
        with dest.open('xb') if dest else contextlib.nullcontext() as out:
            for block in iter(lambda:src.read(4*1024**2),b''):
                digest.update(block)
                if out:
                    check_space(dest.parent,len(block))
                    out.write(block)
                progress(min(1,src.tell()/max(1,size)))
            if out:
                out.flush()
                os.fsync(out.fileno())
    return digest.hexdigest()


def export(state, job, report):
    ids = job['ids']
    mode = job['mode']
    proxies = job['proxies']
    try:
        title = management.component(job['title'].strip())
    except ValueError as exc:
        raise Issue('Check the project name.') from exc
    require(len(title.encode())<=140 and clean(title)==title,'Choose a shorter project name.')
    require(mode in ('project','trim','proxy') and type(proxies) is bool)
    require(isinstance(ids,list) and 1<=len(ids)<=1000 and len(set(ids))==len(ids))
    require(mode!='trim' or len(ids)==1)
    if mode=='proxy':
        proxies = True
    config = state/'destination.txt'
    root = Path(config.read_text()) if config.exists() else DEFAULT
    require(root.is_absolute() and root.is_dir() and not root.is_symlink(),
            'The Mac destination is unavailable.')
    edits = root/'Edits'
    edits.mkdir(exist_ok=True,mode=0o700)
    require(not edits.is_symlink() and edits.is_dir(),'Choose a regular Edits folder.')
    for n in range(10000):
        final = edits/(title if n==0 else f'{title} ({n})')
        if not final.exists() and not final.is_symlink():
            break
    else:
        raise Issue('Choose another project name.')
    reviews = read(state/'clip-reviews.json',{'version':1,'reviews':{}})
    require(reviews['version']==1 and isinstance(reviews['reviews'],dict),'Cannot read clip reviews.')
    rows = []
    with tempfile.TemporaryDirectory(prefix='.takeport-',dir=edits) as work:
        temp = Path(work)
        if mode!='proxy':
            (temp/'Media').mkdir()
        if proxies:
            (temp/'Proxies').mkdir()
        for index,key in enumerate(ids):
            def status(label, ratio=0):
                report(phase='working',message=f'{label} · {index+1} of {len(ids)}',
                       fraction=(index+ratio)/len(ids))
            status('Checking source')
            src,name,expected = source(state,key)
            require(src.suffix.lower() in ('.mov','.mp4','.m4v','.mxf'))
            before = signature(src)
            require(before[2]>0)
            review = reviews['reviews'].get(key,{}) if mode!='proxy' else {}
            validate_review(review)
            info = probe(src)
            first,end = bounds(info,review)
            trimmed = 'inMS' in review or 'outMS' in review
            require(mode!='trim' or trimmed,'Set In or Out in Preview before importing a trim.')
            stem = re.sub(r'[/\\:\x00-\x1f]','_',Path(name).stem).strip('. ') or 'Clip'
            stem = f'{index+1:03d} '+stem.encode()[:130].decode(errors='ignore')
            media = Path('Media')/(stem+(' - Trim.mov' if trimmed else src.suffix))
            proxy = Path('Proxies')/(stem+' - Proxy.mov')
            pixels = info['width']*info['height']*(end-first)
            estimate = (pixels//2 if trimmed else before[2]) if mode!='proxy' else 0
            check_space(temp,estimate+(pixels//16 if proxies else 0))
            stages = 1+int(trimmed)+int(proxies)
            copy = mode!='proxy' and not trimmed
            digest = transfer(src,temp/media if copy else None,
                              lambda f:status('Copying media' if copy else 'Verifying source',f/stages))
            require(not expected or expected==digest,'The original Mac copy has changed.')
            if copy:
                require(digest==transfer(temp/media,None,lambda _:None),'Media copy failed verification.')
            actual = info
            if trimmed:
                status('Rendering trim',1/stages)
                actual = encode(src,temp/media,info,first,end,False,
                                lambda f:status('Rendering trim',(1+f)/stages))
            if proxies:
                status('Creating ProRes Proxy',(stages-1)/stages)
                proxy_source = temp/media if mode!='proxy' else src
                encode(proxy_source,temp/proxy,actual,0,end-first,True,
                       lambda f:status('Creating ProRes Proxy',(stages-1+f)/stages))
            require(signature(src)==before,'Source changed. Refresh and try again.')
            rows.append(dict(name=media.stem,info=actual,review=review,media=final/media,
                             proxy=final/proxy if proxies else None,first=first,end=end,rate=info['rate']))
            status('Verified',1)
        if mode=='project':
            data = document(title,rows)
            ET.fromstring(data)
            (temp/'TakePort.fcpxml').write_bytes(data)
        check_space(temp)
        publish(temp,final)
        return final


def emit(**event):
    print(json.dumps(event),flush=True)


def cancel(*_):
    raise Issue('Export cancelled. Original files are unchanged.')


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM,cancel)
    try:
        job = json.loads(sys.stdin.readline())
        with (STATE/'edit-export.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            folder = export(STATE,job,emit)
        emit(phase='complete',location=str(folder),message='Export complete.')
    except Issue as exc:
        emit(phase='failed',message=str(exc))
    except BlockingIOError:
        emit(phase='failed',message='Another export is running.')
    except (subprocess.SubprocessError,json.JSONDecodeError):
        emit(phase='failed',message='Cannot read the media or edit data. Check the source and FFmpeg.')
    except Exception:
        emit(phase='failed',message='Check the project name, source availability and destination permissions.')


if __name__=='__main__':
    main()
