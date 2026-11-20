"""Build the detailed Section 7.1 model using only the standard library.

Run: python docs/diagrams/build_processing.py
Edit audio_model() or video_model() independently. The supplied Phase 4 image
diagram is reused, with only its detection heading clarified. Video reflects feature/watermark
5214168; creating this model does not merge or deploy that implementation.
"""
import base64
import copy
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)


def element(parent, tag, **attrs):
    return ET.SubElement(parent, f"{{{NS}}}{tag}", {
        key.replace("_", "-"): str(value) for key, value in attrs.items()
    })


def label(parent, x, y, lines, size=14, color="#252c35", bold=False):
    item = element(parent, "text", x=x, y=y, text_anchor="middle",
                   font_family="Arial, sans-serif", font_size=size,
                   font_weight="bold" if bold else "normal", fill=color)
    for i, line in enumerate(lines):
        element(item, "tspan", x=x, dy=0 if i == 0 else size*1.35).text = line


def box(parent, x, y, w, h, lines, fill="white", border="#8291a8", size=14):
    element(parent, "rect", x=x, y=y, width=w, height=h,
            fill=fill, stroke=border, stroke_width=1.6)
    label(parent, x+w/2, y+h/2-(len(lines)-1)*size*.675+size*.32, lines, size)


def diamond(parent, x, y, w, h, lines):
    element(parent, "polygon",
            points=f"{x+w/2},{y} {x+w},{y+h/2} {x+w/2},{y+h} {x},{y+h/2}",
            fill="#fff0c4", stroke="#d99800", stroke_width=1.8)
    label(parent, x+w/2, y+h/2-(len(lines)-1)*9.45+4.5, lines)


def link(parent, points, text=None, at=None, color="#414a55", head=True):
    item = element(parent, "polyline", points=" ".join(f"{x},{y}" for x,y in points),
                   fill="none", stroke=color, stroke_width=1.8)
    if head:
        item.set("marker-end", f"url(#{parent.get('data-model')}-arrow)")
    if text:
        label(parent, *at, [text], size=13, color=color, bold=True)


def page(name, title, height):
    root = ET.Element(f"{{{NS}}}svg", {
        "width": "1800", "height": str(height), "viewBox": f"0 0 1800 {height}",
        "role": "img", "data-model": name, "aria-label": title,
    })
    element(root, "title").text = title
    element(root, "rect", width=1800, height=height, fill="white")
    defs = element(root, "defs")
    marker = element(defs, "marker", id=f"{name}-arrow", markerWidth=8,
                     markerHeight=8, refX=7, refY=4, orient="auto")
    element(marker, "path", d="M0,0 L8,4 L0,8 Z", fill="#414a55")
    label(root, 900, 29, [title], size=23, bold=True)
    box(root, 30, 80, 230, 95, ["Client", "Web UI or API client"], fill="#f4f7fc")
    box(root, 310, 80, 420, 95,
        ["Flask Web API", "Root routes and /system prefix", "mounted by wsgi.py"], fill="#f4f7fc")
    link(root, [(260,127),(310,127)])
    box(root, 810, 55, 960, 145,
        ["Endpoint routing",
         "POST /watermark-jobs -> embedding | POST /detect -> detection",
         "GET /watermark-jobs/{id} -> poll status",
         "GET /watermark-jobs/{id}/result -> download | GET /health -> 200"], fill="#f4f7fc")
    link(root, [(730,127),(810,127)])
    link(root, [(520,175),(520,225),(310,225),(310,350)])
    link(root, [(520,225),(1270,225),(1270,350)])
    return root


def panels(root, req, height, media):
    for x,w,color,border,title in [
        (30,850,"#fbf0ff","#d414ad",f"{req}: WATERMARK GENERATION"),
        (920,850,"#f3f1ff","#6652ff",f"REQ-04 / AC-04: {media.upper()} WATERMARK DETECTION"),
    ]:
        element(root,"rect",x=x,y=300,width=w,height=height-330,
                fill=color,stroke=border,stroke_width=1.8)
        box(root,x,255,w,34,[title],fill=border,border=border,size=16)
        # Match the original diagram's colored section heading and white text.
        heading=root[-1]
        heading.set("fill","white")


def errors(root, x, y, processing=False, background=False):
    lines = (["BACKGROUND FAILURE", "Tool error or unexpected failure",
              "Delete output; mark job failed"] if background else
             ["PROCESSING ERROR", "500: tool unavailable or", "unexpected processing failure"]
             if processing else
             ["INPUT ERROR", "400: missing, empty, or invalid input",
              "413: oversized upload", "415: unsupported format"])
    box(root,x,y,260,115,lines,fill="#fff0f0",border="#f04444",size=13)


def job_sidebar(root, y, accepted_y=None):
    box(root,590,y if accepted_y is None else accepted_y,260,80,
        ["202 Accepted + job ID", "Poll GET /watermark-jobs/{id}"],fill="#e2f1ff",size=13)
    box(root,590,y+110,260,135,
        ["SQLite job state", "queued -> processing", "-> completed / failed",
         "Queued/processing: poll again", "Failed: display job error"],fill="#edf3f8",size=13)
    box(root,590,y+275,260,120,
        ["Download result", "GET /watermark-jobs/{id}/result",
         "200: processed media", "409: not completed", "404: job or file missing"],fill="#edf3f8",size=12)


def audio_model():
    root=page("audio-detail","Section 7.1 - Detailed audio processing",2040)
    panels(root,"REQ-01 / AC-01",2040,"Audio")
    boxes=[
        (350,85,["POST /watermark-jobs", "multipart/form-data: WAV or MP3 file"],"#e0f3ff"),
        (475,155,["Validate input", "File present, non-empty, <=100 MB",
                  "Actual format matches WAV/MP3 extension", "One mono/stereo audio track",
                  "PCM WAV samples complete and readable"],"white"),
        (680,85,["Save temporary upload", "Create SQLite job: queued", "Submit background task"],"white"),
        (815,100,["Set job status: processing", "Decode to 44.1 kHz, 16-bit PCM WAV",
                   "Reject decoded audio exceeding 200 MB"],"white"),
    ]
    for i,(y,h,lines,fill) in enumerate(boxes):
        box(root,80,y,460,h,lines,fill=fill)
        if i: link(root,[(310,boxes[i-1][0]+boxes[i-1][1]),(310,y)])
    errors(root,590,485)
    link(root,[(540,550),(590,550)],"Invalid",(565,539),"#e52b35")
    job_sidebar(root,1000,accepted_y=680)
    link(root,[(540,722),(590,722)],color="#1780e8")
    errors(root,590,805,processing=True,background=True)
    link(root,[(540,865),(590,865)],"Failure",(565,854),"#e52b35")
    link(root,[(310,915),(310,955)])
    diamond(root,80,955,460,110,["Does audiowmark recover", "the application's existing message?"])
    link(root,[(80,1010),(55,1010),(55,1100),(190,1100),(190,1130)],"Yes",(90,1090),"#079447")
    link(root,[(540,1010),(565,1010),(565,1100),(455,1100),(455,1130)],"No",(530,1090),"#e52b35")
    box(root,80,1130,220,85,["Copy original encoded file", "without re-encoding"],size=13)
    box(root,345,1130,220,100,["Embed application's", "128-bit message", "audiowmark; strength 10"],size=13)
    link(root,[(455,1230),(455,1270)])
    box(root,345,1270,220,100,["Save marked audio", "WAV: marked PCM WAV", "MP3: encode at 192 kbps"],size=13)
    link(root,[(190,1215),(190,1400),(310,1400)],head=False)
    link(root,[(455,1370),(455,1400),(310,1400)],head=False)
    link(root,[(310,1400),(310,1430)])
    box(root,80,1430,460,100,["Verify FINAL saved output", "Check output size <=100 MB",
                            "Decode WAV/MP3 and run audiowmark"])
    link(root,[(310,1530),(310,1570)])
    diamond(root,80,1570,460,110,["Does a recovered message match", "the expected application message?"])
    link(root,[(80,1625),(55,1625),(55,1720),(190,1720),(190,1750)],"Yes",(90,1710),"#079447")
    link(root,[(540,1625),(565,1625),(565,1720),(455,1720),(455,1750)],"No",(530,1710),"#e52b35")
    box(root,80,1750,220,85,["Set job status:","completed"],fill="#e2f8e5",border="#079447")
    box(root,345,1750,220,85,["Delete output", "Set job status: failed"],fill="#fff0f0",border="#e52b35",size=13)
    box(root,80,1880,770,85,["Audio payload: fixed public 128-bit application message",
                          "Audio does not encode the image/video survey payload"])

    detection=[
        (350,85,["POST /detect", "multipart/form-data: WAV or MP3 file"],"#e0f3ff"),
        (475,155,["Validate input", "File present, non-empty, <=100 MB",
                  "Matching format; mono/stereo track", "Check PCM WAV data integrity"],"white"),
        (680,100,["Save temporary upload", "Decode to 44.1 kHz, 16-bit PCM WAV",
                   "Decoded size <=200 MB"],"white"),
        (830,100,["Run audiowmark detection", "Read candidate messages", "from its JSON report"],"white"),
    ]
    for i,(y,h,lines,fill) in enumerate(detection):
        box(root,1040,y,460,h,lines,fill=fill)
        if i: link(root,[(1270,detection[i-1][0]+detection[i-1][1]),(1270,y)])
    errors(root,1510,485)
    link(root,[(1500,550),(1510,550)],"Invalid",(1536,468),"#e52b35")
    errors(root,1510,805,processing=True)
    link(root,[(1500,880),(1510,880)],"Failure",(1541,789),"#e52b35")
    link(root,[(1270,930),(1270,980)])
    diamond(root,1040,980,460,120,["Does any recovered candidate", "match the application's message?"])
    link(root,[(1040,1040),(980,1040),(980,1190),(1135,1190),(1135,1220)],"Yes",(1015,1180),"#079447")
    link(root,[(1500,1040),(1560,1040),(1560,1190),(1550,1190),(1550,1220)],"No",(1590,1180),"#e52b35")
    box(root,960,1220,350,145,["200 OK", "detected: true", "confidence: 1.0", "mediaKind: audio"],fill="#e2f8e5",border="#079447")
    box(root,1375,1220,350,145,["200 OK", "detected: false", "confidence: 0.0", "mediaKind: audio"],fill="#fff0f0",border="#e52b35")
    return root


def video_model():
    root=page("video-detail","Section 7.1 - Detailed MP4 processing",3060)
    element(root,"desc").text="Implementation source: feature/watermark at commit 5214168, not merged by this diagram."
    panels(root,"REQ-03 / AC-03",3060,"Video")
    stages=[
        (350,85,["POST /watermark-jobs", "MP4 file; ai_status; repeated ai_tools"],"#e0f3ff"),
        (475,135,["Validate input", "File present, non-empty, <=100 MB",
                  "Valid survey; one MP4 video track", "Optional mono/stereo audio track"],"white"),
        (650,155,["Validate video properties", "<=30 s; constant frame rate <=60 fps",
                  "<=1,800 frames; resolution within 4K limits", "Even dimensions; minimum 96 x 96",
                  "Aligned tracks; no rotation metadata"],"white"),
        (845,85,["Save upload; create queued SQLite job", "Submit background task"],"white"),
        (970,85,["Set job status: processing", "Encode survey payload: 112 bits"],"white"),
        (1095,115,["Process EVERY video frame", "Central region up to 320 x 240",
                    "BGR -> YUV luminance -> Haar DWT", "Batched DCT/SVD watermarking; strength 96"],"white"),
        (1250,85,["Reconstruct marked frames", "Encode H.264 / YUV420 video"],"white"),
    ]
    for i,(y,h,lines,fill) in enumerate(stages):
        box(root,80,y,460,h,lines,fill=fill)
        if i: link(root,[(310,stages[i-1][0]+stages[i-1][1]),(310,y)])
    errors(root,590,485)
    link(root,[(540,540),(590,540)],"Invalid",(565,527),"#e52b35")
    errors(root,590,970,processing=True,background=True)
    link(root,[(540,1012),(590,1012)],"Failure",(565,998),"#e52b35")
    job_sidebar(root,1170,accepted_y=845)
    link(root,[(540,887),(590,887)],color="#1780e8")
    link(root,[(310,1335),(310,1375)])
    diamond(root,80,1375,460,105,["Does the source contain", "an audio track?"])
    link(root,[(310,1480),(310,1530)],"Yes",(336,1512),"#079447")
    box(root,80,1530,460,120,["Extract source audio as PCM WAV", "Record whether audio verification is required",
                            "Non-silent source + video >=5 s: required", "Attempt audiowmark embedding; strength 10"],size=13)
    link(root,[(80,1427),(55,1427),(55,1740),(80,1740)],"No",(65,1670),"#e52b35")
    link(root,[(310,1650),(310,1690)])
    box(root,80,1690,460,100,["Produce final MP4", "Combine marked video and 192 kbps AAC audio",
                            "No source audio: retain video-only output"],size=13)
    link(root,[(310,1790),(310,1830)])
    box(root,80,1830,460,100,["Verify output properties", "Output <=100 MB; preserve frame count,",
                            "duration and audio-track presence"],size=13)
    link(root,[(310,1930),(310,1970)])
    box(root,80,1970,460,100,["Verify final watermarks", "Sample up to five frames; validate survey payload",
                            "Detect audio watermark if audio exists"],size=13)
    link(root,[(310,2070),(310,2120)])
    diamond(root,80,2120,460,125,["Is audio optional in source AND output,", "but its watermark was not detected?"])
    link(root,[(540,2182),(715,2182),(715,2250)],"Yes",(620,2172),"#079447")
    box(root,590,2250,260,150,["Rebuild MP4 using original sound", "re-encoded as AAC", "Check output size again", "Repeat watermark detection"],size=13)
    link(root,[(80,2182),(55,2182),(55,2400),(310,2400)],"No",(75,2345),"#e52b35",head=False)
    link(root,[(715,2400),(310,2400)],head=False)
    link(root,[(310,2400),(310,2440)])
    diamond(root,80,2440,460,140,["Does the visual payload match", "the expected survey, AND", "does all required audio verify?"])
    link(root,[(80,2510),(55,2510),(55,2690),(190,2690),(190,2720)],"Yes",(90,2680),"#079447")
    link(root,[(540,2510),(565,2510),(565,2690),(455,2690),(455,2720)],"No",(530,2680),"#e52b35")
    box(root,80,2720,220,90,["Set job status:","completed"],fill="#e2f8e5",border="#079447")
    box(root,345,2720,220,90,["Delete output", "Set job status: failed"],fill="#fff0f0",border="#e52b35",size=13)

    det=[
        (350,85,["POST /detect", "multipart/form-data: MP4 file"],"#e0f3ff"),
        (475,135,["Validate MP4 input", "Apply size, track, timing,", "frame-rate and resolution checks"],"white"),
        (650,105,["Sample up to five frames", "Decode central luminance regions", "Extract DWT/DCT/SVD watermark bits"],"white"),
        (795,155,["Recover visual payload", "Validate individual frame payloads",
                  "Attempt temporal majority recovery", "ECC -> CRC32 -> field validation",
                  "Reject conflicting valid payloads"],"white"),
        (990,105,["Process audio if present", "Extract PCM audio; detect application message",
                  "Determine whether audio verification is required"],"white"),
    ]
    for i,(y,h,lines,fill) in enumerate(det):
        box(root,1040,y,460,h,lines,fill=fill,size=13)
        if i: link(root,[(1270,det[i-1][0]+det[i-1][1]),(1270,y)])
    errors(root,1510,485)
    link(root,[(1500,540),(1510,540)],"Invalid",(1535,467),"#e52b35")
    errors(root,1510,805,processing=True)
    link(root,[(1500,875),(1510,875)],"Failure",(1540,789),"#e52b35")
    link(root,[(1270,1095),(1270,1140)])
    diamond(root,1040,1140,460,130,["Is audio verification required?", "Non-silent track; video >=5 seconds"])
    link(root,[(1040,1205),(975,1205),(975,1330),(1135,1330),(1135,1360)],"Yes",(1015,1320),"#079447")
    link(root,[(1500,1205),(1565,1205),(1565,1330),(1550,1330),(1550,1360)],"No",(1600,1320),"#e52b35")
    box(root,960,1360,350,90,["Require visual AND audio detection"],size=13)
    box(root,1375,1360,350,90,["Require visual detection", "Report actual audio result separately"],size=13)
    link(root,[(1135,1450),(1135,1510),(1270,1510)],head=False)
    link(root,[(1550,1450),(1550,1510),(1270,1510)],head=False)
    link(root,[(1270,1510),(1270,1550)])
    diamond(root,1040,1550,460,110,["Are all required components detected?"])
    link(root,[(1040,1605),(975,1605),(975,1740),(1135,1740),(1135,1770)],"Yes",(1015,1730),"#079447")
    link(root,[(1500,1605),(1565,1605),(1565,1740),(1550,1740),(1550,1770)],"No",(1600,1730),"#e52b35")
    for x,detected,fill,border in [(960,"true","#e2f8e5","#079447"),(1375,"false","#fff0f0","#e52b35")]:
        box(root,x,1770,350,220,["200 OK",f"detected: {detected}","mediaKind: video",
            "visualDetected; audioPresent", "audioDetected; audioRequired",
            "sampledFrames; matchingFrames", "temporalRecovery; confidence",
            "Survey fields when visual payload is valid"],fill=fill,border=border,size=13)
    box(root,960,2100,765,120,["Visual payload: 14 bytes (112 bits)",
        "AI status (1) + tool count (1) + tool IDs (4) + CRC32 (4) + ECC (4)",
        "Shared survey structure with images; video uses its own frame codec"],size=14)
    box(root,960,2270,765,90,["Audio payload: fixed public 128-bit application message",
        "Video audio uses the same application marker as standalone audio"],size=14)
    return root


def save(root, name):
    ET.indent(root)
    target=HERE/name
    ET.ElementTree(root).write(target,encoding="utf-8",xml_declaration=True)
    print(target)


def main():
    audio,video=audio_model(),video_model()
    save(audio,"system-processing-audio.svg")
    save(video,"system-processing-video.svg")
    data=(HERE/"source"/"phase4-processing-baseline.png").read_bytes()
    width,height=struct.unpack(">II",data[16:24])
    original=ET.Element(f"{{{NS}}}svg",{"width":str(width),"height":str(height),
        "viewBox":f"0 0 {width} {height}","role":"img","aria-label":"Phase 4 image processing model with clarified detection heading"})
    element(original,"image",width=width,height=height,href="data:image/png;base64,"+base64.b64encode(data).decode())
    # Overlay only the title bar; preserve all image-processing boxes and arrows.
    element(original,"rect",x=2650,y=856,width=1200,height=77,fill="#6652ff")
    label(original,3250,908,["REQ-04 / AC-04: IMAGE WATERMARK DETECTION"],size=37,color="white",bold=True)
    save(original,"system-processing-images.svg")
    overview=ET.Element(f"{{{NS}}}svg",{"width":"6150","height":"3190",
        "viewBox":"0 0 6150 3190","role":"img","aria-label":"Section 7.1 detailed system processing: image, audio and video"})
    element(overview,"rect",width=6150,height=3190,fill="white")
    label(overview,1200,40,["SECTION 7.1 - EXISTING IMAGE PROCESSING FLOW"],size=25,bold=True)
    original.set("x","0");original.set("y","90");original.set("width","2400")
    original.set("height",str(2400*height/width));overview.append(original)
    for model,x in [(audio,2460),(video,4320)]:
        nested=copy.deepcopy(model)
        nested.set("x",str(x));nested.set("y","90")
        overview.append(nested)
    element(overview,"desc").text=("Image model reused from P4 7.1.png with only its detection heading clarified. Audio reflects main; "
        "video reflects feature/watermark commit 5214168. This diagram does not claim deployment or continuous coverage.")
    save(overview,"system-processing.svg")


if __name__=="__main__":
    main()
