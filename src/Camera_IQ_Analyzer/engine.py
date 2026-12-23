"""Windows v0.4.3 bridge for the published coffee example."""
import sys, io, math, hashlib, ctypes
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'Phase02B'))
from iq_input import luma, decode, MAX_BYTES, MAX_PIXELS
from scipy.ndimage import gaussian_filter
PUBLIC_PATH=Path(__file__).resolve().parents[2]/'examples'/'coffee.png'
PUBLIC_SHA='cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7'
CANDIDATES = (("bypass",0), ("weak",.5), ("strong",1.2))

VERSION='0.4.3'

M=1024**2

LIMIT=2560*M

def digest(data):
    return hashlib.sha256(data).hexdigest()

def bounded(path,limit):
    p=Path(path)
    if p != PUBLIC_PATH or p.resolve()!=PUBLIC_PATH or p.is_symlink(): raise ValueError("Example path required")
    if not p.is_file() or p.stat().st_size>limit: raise ValueError('Missing or too large: '+p.name)
    with p.open('rb') as f: data=f.read(limit+1)
    if len(data)>limit: raise ValueError('Size changed')
    return data

def memory():
    counters=(ctypes.c_size_t*10)()
    counters[0]=ctypes.sizeof(counters)
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(counters),ctypes.sizeof(counters)):
        raise OSError('Working set unavailable')
    return counters[2],counters[1]

def admit(extra):
    buf=(ctypes.c_ulonglong*8)()
    buf[0]=64
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(buf)) or extra+256*M>buf[2] or memory()[0]+extra>LIMIT:
        raise MemoryError('Memory budget exceeded (2560 MiB including GUI)')

FORMATS={'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.bmp':'BMP','.tif':'TIFF','.tiff':'TIFF','.webp':'WEBP'}

def available():
    buf=(ctypes.c_ulonglong*8)()
    buf[0]=ctypes.sizeof(buf)
    return buf[2] if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(buf)) else 0

def frame(path):
    from PIL import ImageOps,UnidentifiedImageError
    step='경로 확인'
    p=Path(path)
    if p != PUBLIC_PATH or p.resolve()!=PUBLIC_PATH or p.is_symlink(): raise ValueError("Example path required")
    fmt=FORMATS.get(p.suffix.lower())
    size='미확인'
    length=None
    try:
        if not p.exists():raise ValueError('파일이 없습니다. 위치를 확인하세요.')
        p=p.resolve(strict=True)
        if not p.is_file():raise ValueError('이미지 파일을 선택하세요.')
        step='파일 크기'
        length=p.stat().st_size
        if not length:raise ValueError('0 Byte 파일입니다. 완전한 원본을 선택하세요.')
        if length>MAX_BYTES:raise ValueError(f'{length:,} bytes · 상한 {MAX_BYTES:,} bytes를 초과합니다.')
        step='형식 확인'
        if not fmt:raise ValueError(f'{p.suffix.upper()} 형식은 지원하지 않습니다. JPEG, PNG, WebP, BMP, TIFF를 선택하세요.')
        admit(2*length+32*M)
        data=bounded(p,MAX_BYTES)
        if digest(data)!=PUBLIC_SHA: raise ValueError("Unknown photo")
        if len(data)!=length:raise ValueError('읽는 동안 파일 크기가 바뀌었습니다. 다시 여세요.')
        if data[:4]==b'RIFF' and data[8:12]==b'WEBP':
            if fmt!='WEBP':raise UnidentifiedImageError('확장자와 실제 형식(WebP)이 다릅니다.')
            if data[12:16]==b'VP8 ' and len(data)>=30:limits(*(int.from_bytes(data[i:i+2],'little')&16383 for i in (26,28)))
            if data[12:16]==b'VP8L' and len(data)>=25:
                packed=int.from_bytes(data[21:25],'little');limits((packed&16383)+1,((packed>>14)&16383)+1)
            if data[12:16]==b'VP8X' and len(data)>=30:
                w,h=(1+int.from_bytes(data[i:i+3],'little') for i in (24,27))
                limits(w,h)
                if data[20]&2:raise ValueError('Animated WebP는 지원하지 않습니다. 단일 프레임을 선택하세요.')
            admit(4*MAX_PIXELS+2*length)
        step='이미지 헤더'
        with Image.open(io.BytesIO(data),formats=list(set(FORMATS.values()))) as im:
            if im.format!=fmt:raise UnidentifiedImageError(f'확장자와 실제 형식({im.format})이 다릅니다. 원본 형식을 확인하세요.')
            w,h=im.size
            size=f'{w} × {h}'
            step='해상도 검사'
            limits(w,h)
            step='디코딩 메모리'
            admit(48*w*h+2*length+32*M)
            step='프레임 검사'
            if getattr(im,'n_frames',1)!=1:raise ValueError('여러 프레임이 있습니다. 단일 프레임 파일을 선택하세요.')
            grey16=im.mode in ('I;16','I;16B','I;16L')
            if not grey16 and im.mode not in ('L','LA','RGB','RGBA','P','CMYK'):raise ValueError(f'채널 또는 Bit Depth 미지원 ({im.mode})')
            if not grey16 and ((fmt=='PNG' and data[24]==16) or (fmt=='TIFF' and max(im.tag_v2.get(258,(8,)))>8)):
                raise ValueError('16 bit는 Grayscale만 지원합니다.')
            step='디코딩'
            if fmt=='PNG':im.verify()
        reason='Viewer only'
        with Image.open(io.BytesIO(data),formats=[fmt]) as im:
            im.load()
            step='EXIF 및 채널 변환'
            orientation=im.getexif().get(274,1)
            if orientation not in range(1,9):raise ValueError('EXIF 방향 값이 올바르지 않습니다.')
            notes=[]
            if orientation!=1:notes.append(f'EXIF {orientation} 방향 보정')
            if 'icc_profile' in im.info:notes.append('ICC 변환 없음')
            if 'gamma' in im.info:notes.append('Gamma 보정 없음')
            if 'A' in im.getbands() or 'transparency' in im.info:notes.append('Alpha 제외')
            if im.mode=='CMYK':notes.append('CMYK → RGB 근사')
            if fmt=='PNG' and data[24:26]==b'\x08\x02' and orientation==1:
                try:
                    rgb,_=decode(data,(w,h))
                    reason='' if min(w,h)>=384 else 'Below 384 px'
                except ValueError as exc:reason=str(exc)
            if reason:
                src=ImageOps.exif_transpose(im) if orientation!=1 else im
                rgb=np.asarray(src,dtype=np.uint16) if grey16 else np.asarray(src.convert('RGB'))
            h,w=rgb.shape[:2]
        step='표시 배열 생성'
        y=rgb/65535. if grey16 else luma(rgb)
        gray=Image.fromarray(np.rint(y*255).astype('uint8'))
        return dict(gray=gray,path=str(p),sha=digest(data),size=[w,h],depth=16 if grey16 else 8,
                    format=fmt,reason=reason,rgb=rgb,y=y,display=gray if grey16 else Image.fromarray(rgb),notes=notes)
    except Exception as exc:
        exc.iq_context=dict(stage=step,file=p.name,format=fmt,size=size,bytes=length,available=available())
        raise

def limits(w,h):
    if not (0<w<=65535 and 0<h<=65535 and w*h<=MAX_PIXELS):
        raise ValueError(f'{w} × {h} ({w*h/1e6:.2f} MP) · 최대 24 MP, 한 변 65,535 px입니다. 별도 축소본을 선택하세요. 원본은 축소하지 않습니다.')

def validate(rois,size):
    if not isinstance(rois,list) or len(rois)>256: raise ValueError('ROI count')
    ids=set()
    for r in rois:
        i=r['id']
        if not isinstance(i,str) or not 1<=len(i)<=48 or not i[0].isalnum() or not i.isprintable() or i in ids: raise ValueError('Invalid or duplicate ID · ID는 중복 없이 지정하세요.')
        ids.add(i)
        x,y,w,h=[r[k] for k in ('x','y','w','h')]
        if any(type(n)!=int for n in (x,y,w,h)) or min(x,y)<0 or min(w,h)<1 or x+w>size[0] or y+h>size[1]: raise ValueError('ROI outside image / empty · 원본 범위와 크기를 확인하세요.')
        if r['kind'] not in ('flat','texture','edge','general') or type(r['locked'])!=bool or type(r['angle']) not in (float,int) or not -360<=r['angle']<=360: raise ValueError('Invalid type / normal angle')
        for key in ('name','parent','source'):
            value=r.get(key,'')
            if not isinstance(value,str) or len(value)>48 or value and not value.isprintable():raise ValueError('ROI 이름 또는 출처 오류')
        if type(r.get('hidden',False))!=bool:raise ValueError('ROI 표시 상태 오류')
    return rois

def verify(frames):
    for f in frames:
        if digest(bounded(f['path'],MAX_BYTES))!=f['sha']: raise ValueError('Input changed')
