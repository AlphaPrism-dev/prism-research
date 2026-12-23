# E2300021 - 3:2 sample entries, track headers and decoded control frames

2026-12-12. Sony ILCE-6400 2.00 updater, ELF32 ARM libmpr.so, 12,740,352 bytes, SHA-256 40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12.

With host-supplied 1920x1280 and 3840x2560 geometry, the updater recorder projection preserves coded and display dimensions, its width check admits both inputs, and separate original sample-table and track-header writers emit matching dimensions. Substituting the firmware-generated avc1 entry into the corresponding one-frame host MP4 preserves the decoded frame. The host supplies the encoded sample, SPS/PPS, timing, offsets and movie container. The native camera encoder and stock recording mode were outside this replay.

| Firmware path (ELF VA) | Observation |
| --- | --- |
| Recorder projection at 0x7d92c2, 0x7d9346 and 0x7d9818 | Coded and display sizes match the supplied geometry. Each projection stops before the track call. |
| Recorder width gate at 0x7da708 | Fields +0x64 and +0x66 reach the template at +8 and +10. Both media fixtures reach the admitted branch at 0x7da810. |
| AVC entry creation at 0x7f52d4 and sample-table write at 0x836ef4 | The emitted avc1 width and height are big-endian 16-bit values at box offsets +32 and +34. Its avcC matches the host encoder configuration byte for byte. |
| Track-header serialization at 0x836fa4 | Independent version 0 and 1 headers contain the supplied 16.16 display dimensions at box offsets +0x54/+0x58 and +0x60/+0x64. |

The generated MP4 retains the host track header, sample timing, media data and chunk offsets. Only the sample entry is replaced and its ancestor box sizes adjusted. The harness checks that mdat precedes moov, so the size change cannot move a sample. The separate firmware track-header fixture uses its own timing and matrix. The result establishes consistency of these writer paths for the supplied inputs. A continuous encoder-to-muxer trace for either mode remains open. No physical device was used.

| Size | avc1 bytes | SHA-256 of firmware stbl | SHA-256 of YUV420P decoded frame, source and replay |
| --- | ---: | --- | --- |
| 1920x1280 | 133 | 5a970ab33cb70c7499cb0faa8e81250175304e000a172451cece4ef51c3a69ce | 535e72f4d86a70cf07b0d68ba9b39ecb79d434c877b7736559ba1a92f68a3715 |
| 3840x2560 | 134 | 3cd31c24a8afac8b63ea34fd46e7c4354a8e87aabc89350914ae7d76882f15ea | 77eac1856d3664d35b614f92acca4ea4d5d22a2c680b3076c8538a0f3bc3b9d2 |

## Reproduction

The replay uses the original [E9830 sample-table fixture](9830-libmpr-record-side-avc-stbl.md), [E9845 geometry projection](9845-libmpr-stock-recorder-geometry-handoff.md) and [E2881 header offsets](2881-libmpr-tkhd-dimension-offsets.md). Run the knowledge-map query for each entry above before examining evidence. Use the Sony updater tree specified above, the repository Python environment, and FFmpeg with libx264. These hashes were observed on Windows using the FFmpeg 7.1 executable from imageio-ffmpeg 0.6.0. Encoder builds may produce different frame or parameter-set hashes. Every run checks equality against its own independent input and byte oracles.

Save the Python below in artifacts/analysis/e2965.py. From the repository root:

~~~powershell
$env:PYTHONPATH='.'
python -m pip install --no-deps --target artifacts/analysis/e2965-packages imageio-ffmpeg==0.6.0
$ff=(Get-ChildItem artifacts/analysis/e2965-packages -Filter '*.exe' -Recurse | Select-Object -First 1).FullName
python artifacts/analysis/e2965.py $ff
python artifacts/analysis/e2965.py $ff --reverse
~~~

Each pass exercised both sizes at ELF bases 0x02000000 and 0x06000000. Reversing the layout order reproduced both sample-table and frame hashes. The script writes fixture MP4s only under artifacts/analysis. The original 1080-height E9830 receipt can also be verified with the existing module and --tree pointing to the extracted 0700_part_image/dev.

~~~python
"""Offline 3:2 media fixture. Run from the repository root with its Python environment."""
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack_from
import json
import subprocess
import sys
from tools.research import libmpr_recorder_avc_stbl as mux
from tools.research import libmpr_recorder_geometry as geometry
from tools.research import libmpr_mp4_writers as writers


def child(data, start, end, kind):
    hits = []
    while start < end:
        size, tag = unpack_from(">I4s", data, start)
        assert 8 <= size <= end-start
        if tag == kind:
            hits.append((start,size))
        start += size
    assert start == end and len(hits) == 1
    return hits[0]


def path_to_entry(data, root):
    start, end = 0, len(data)
    chain = []
    for tag in root:
        pos, size = child(data, start, end, tag.encode())
        chain.append((pos,size))
        start, end = pos + (16 if tag=="stsd" else 8), pos+size
    return chain


def verify(tree, ffmpeg, work, width, height, bases):
    stem = f"{width}x{height}"
    source = work / (stem+"-source.mp4")
    final = work / (stem+"-replay.mp4")
    def ff(*args):
        return subprocess.run([ffmpeg,"-nostdin","-hide_banner","-loglevel","error",
                               "-y",*map(str,args)],capture_output=True,check=True).stdout
    ff("-f","lavfi","-i",f"testsrc2=size={stem}:rate=1","-frames:v","1","-an","-c:v","libx264",
       "-threads","1","-profile:v","baseline","-preset","ultrafast","-pix_fmt","yuv420p",source)
    source_bytes=source.read_bytes()
    chain=path_to_entry(source_bytes,"moov trak mdia minf stbl stsd avc1".split())
    old,old_size=chain[-1]
    mdat,mdat_size=child(source_bytes,0,len(source_bytes),b"mdat")
    assert mdat+mdat_size<=chain[0][0]
    ac,n=child(source_bytes,old+86,old+old_size,b"avcC")
    avcc=source_bytes[ac+8:ac+n]
    assert avcc[0]==1 and avcc[1]==66 and avcc[5]&31==1
    sps_len=int.from_bytes(avcc[6:8],"big")
    sps=avcc[8:8+sps_len]
    pos=8+sps_len
    assert avcc[pos]==1
    pps_len=int.from_bytes(avcc[pos+1:pos+3],"big")
    pps=avcc[pos+3:]
    assert len(pps)==pps_len
    layouts=[]
    for base in bases:
        projected=geometry.projection(writers.Machine(tree,base),width,height)
        assert projected["coded"]==projected["display"]==[width,height]
        for media in (0x58415643,0x4d534e56):
            assert mux.width_guard(mux.Machine(tree,base),width,media,height)["status"]=="admitted"
        m=mux.Machine(tree,base)
        result=mux.build(m,[(width,height,(*avcc[1:4],avcc[4]&3),(sps,),(pps,))])
        stbl=m.read(m.buffer,result["stbl_bytes"])
        assert sha256(stbl).hexdigest()==result["stbl_sha256"]
        pos,size=path_to_entry(stbl,"stbl stsd avc1".split())[-1]
        entry=stbl[pos:pos+size]
        assert unpack_from(">HH",entry,32)==(width,height)
        c,n=child(entry,86,len(entry),b"avcC")
        assert entry[c+8:c+n]==avcc
        for version in (0,1):
            machine=writers.Machine(tree,base)
            tk=writers.tkhd(machine,version,width<<16,height<<16,0)
            actual=machine.read(machine.buffer,tk["size"])
            offset=(0x54,0x60)[version]
            assert unpack_from(">II",actual,offset)==(width<<16,height<<16)
        layouts.append((entry,sha256(stbl).hexdigest()))
    assert layouts[0]==layouts[1]
    entry=layouts[0][0]
    output=bytearray(source_bytes)
    for pos,size in chain[:-1]:
        output[pos:pos+4]=pack(">I",size+len(entry)-old_size)
    output[old:old+old_size]=entry
    assert output[mdat:mdat+mdat_size]==source_bytes[mdat:mdat+mdat_size]
    final.write_bytes(output)
    def decoded(path):
        raw=ff("-i",path,"-map","0:v:0","-frames:v","1","-pix_fmt","yuv420p","-f","rawvideo","pipe:1")
        assert len(raw)==width*height*3//2
        return sha256(raw).hexdigest()
    pixels=decoded(final)
    assert pixels==decoded(source)
    return {"size":stem,"entry_bytes":len(entry),"stbl_sha256":layouts[0][1],"decoded_frame_sha256":pixels}


if __name__=="__main__":
    tree=next(Path("firmware").rglob("0700_part_image/dev"))
    work=Path("artifacts/analysis/three-by-two-container")
    work.mkdir(exist_ok=True,parents=True)
    bases=(0x02000000,0x06000000)
    if "--reverse" in sys.argv[2:]:
        bases=bases[::-1]
    print(json.dumps([verify(tree,sys.argv[1],work,w,h,bases) for w,h in [(1920,1280),(3840,2560)]],indent=2))
~~~
