# montar.py: "Um dia, um plano só" — trechos reais + passagens de IA + voz limpa da v247 + trilha 70 abas sem o ducking + fecho da marca
import json, subprocess, numpy as np, soundfile as sf
R=lambda *a: subprocess.run(list(a),check=True)
FONT="/home/user/creat-mtt-studio/projetos/creat-mtt/aba71/animatic/fontes/LilitaOne-Regular.ttf"
SR=48000; VEL=1.1
e=json.load(open("../conf_v247/edl.json"))
# 1) trilha sem ducking: devolve +10 dB onde a v247 tinha voz (ataque 0,4 s, soltura 0,55 s)
tr,sr=sf.read("trilha.flac",always_2d=True); assert sr==SR
n=len(tr); g=np.zeros(n)
for v in e["voz"]:
    a,b=int(v["t0"]*SR),int(v["t1"]*SR); g[max(0,a):min(n,b)]=1.0
# suaviza com ataque/soltura (aprox.: média móvel 0,45 s)
k=int(0.45*SR); g=np.convolve(g,np.ones(k)/k,mode="same")
tr=tr*(10**(10*g/20))[:,None]
def seg(a,dur): return tr[int(a*SR):int((a+dur)*SR)]
# 2) peças de vídeo
pecas=[]
def real(nome,src_t0,dur,setpts=None):
    vf="setpts=PTS/%s"%VEL if setpts else "null"
    R("ffmpeg","-v","error","-y","-i",f"real/{nome}.mov","-t",str(dur*(VEL if setpts else 1)),"-vf",vf+",fps=30,format=yuv420p","-an","-c:v","libx264","-crf","14","-preset","fast",f"v_{nome}.mp4")
    return f"v_{nome}.mp4"
def ia(nome):
    R("ffmpeg","-v","error","-y","-i",f"{nome}.mp4","-vf","scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p","-an","-c:v","libx264","-crf","14","-preset","fast",f"v_{nome}.mp4")
    return f"v_{nome}.mp4"
def dur(f): return float(subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",f],capture_output=True,text=True).stdout)
seq=[("R0",real("R0",1.50,2.96/VEL*1.0,True)),("R1",real("R1",6.98,2.42/VEL,True)),("T1",ia("T1")),("R2",real("R2",0,2.0)),("T2",ia("T2")),
     ("R3",real("R3",0,1.95)),("T3",ia("T3")),("R4",real("R4",0,3.45/VEL,True))]
t=0; marcas={}
for n,f in seq: d=dur(f); marcas[n]=(round(t,3),round(t+d,3)); t+=d
R("ffmpeg","-v","error","-y","-i","real/F_fecho.mov","-vf","fps=30,format=yuv420p","-an","-c:v","libx264","-crf","14","-preset","fast","v_F.mp4")
marcas["F"]=(round(t,3),round(t+dur("v_F.mp4"),3)); T=marcas["F"][1]
open("lista.txt","w").write("".join(f"file '{f}'\n" for _,f in seq)+"file 'v_F.mp4'\n")
R("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i","lista.txt","-c","copy","video_sem_texto.mp4")
# 3) texto: gancho + chips de hora real
def esc(s): return s.replace(":","\\:").replace("'","")
txt=[]
def chip(s,a,b): txt.append(f"drawbox=x=48:y=300:w={34+len(s)*19}:h=56:color=0x111111@0.82:t=fill:enable='between(t,{a},{b})',"
                             f"drawbox=x=64:y=322:w=12:h=12:color=0xE10600@1:t=fill:enable='between(t,{a},{b})',"
                             f"drawtext=fontfile={FONT}:text='{esc(s)}':x=88:y=312:fontsize=32:fontcolor=white:enable='between(t,{a},{b})'")
gA,gB=0.15,2.6
txt.append(f"drawtext=fontfile={FONT}:text='UM DIA.':x=(w-text_w)/2:y=1180:fontsize=118:fontcolor=white:borderw=6:bordercolor=0x111111:enable='between(t,{gA},{gB})'")
txt.append(f"drawtext=fontfile={FONT}:text='SEM PARAR.':x=(w-text_w)/2:y=1310:fontsize=118:fontcolor=0xE10600:borderw=6:bordercolor=0x111111:enable='between(t,{gA+0.35},{gB})'")
chip("10:26 · SUPER KAL",marcas["R0"][0]+0.3,marcas["R1"][1])
chip("13:12 · ESTRADA",marcas["R2"][0],marcas["R2"][1])
chip("17:21 · ELITE DRAKO",marcas["R3"][0],marcas["R3"][1])
chip("19:18 · NOVO SEGUIDOR",marcas["R4"][0],marcas["R4"][1]-0.1)
R("ffmpeg","-v","error","-y","-i","video_sem_texto.mp4","-vf",",".join(txt),"-c:v","libx264","-crf","15","-preset","medium","-pix_fmt","yuv420p","video.mp4")
# 4) áudio: trilha (do 9,0 s, a virada) até o fecho + voz limpa da v247 nas falas + áudio do fecho
mus=seg(9.0,marcas["F"][0]+0.6)*0.9
fade=int(0.6*SR); mus[-fade:]*=np.linspace(1,0,fade)[:,None]
voz,_=sf.read("voz.flac",always_2d=True)
out=np.zeros((int(T*SR)+SR,2))
gd=np.zeros(len(mus))
for vid,pos in (("B2.S.0",marcas["R0"][0]),("B2.S.1",marcas["R1"][0]),("B8.5.0",marcas["R4"][0])):
    v=next(x for x in e["voz"] if x["id"]==vid); a=int(pos*SR); b=int((pos+v["t1"]-v["t0"])*SR); gd[max(0,a):min(len(gd),b)]=1
kk=int(0.4*SR); gd=np.convolve(gd,np.ones(kk)/kk,mode="same")
mus=mus*(10**(-9*gd/20))[:,None]
out[:len(mus)]+=mus
def pv(vid,pos,mais=0.0):
    v=next(x for x in e["voz"] if x["id"]==vid); a=int(v["t0"]*SR); b=int((v["t1"]+mais)*SR); s=voz[a:b]; p=int(pos*SR); out[p:p+len(s)]+=s
pv("B2.S.0",marcas["R0"][0]); pv("B2.S.1",marcas["R1"][0])
pv("B8.5.0",marcas["R4"][0])
# duck simples da trilha sob a voz (-9 dB)
fa,_=sf.read("real/F_fecho.mov") if False else (None,None)
R("ffmpeg","-v","error","-y","-i","real/F_fecho.mov","-vn","-ac","2","-ar",str(SR),"fecho.wav")
fw,_=sf.read("fecho.wav",always_2d=True); p=int(marcas["F"][0]*SR); out[p:p+len(fw)]+=fw[:len(out)-p]
out=out[:int(T*SR)]
sf.write("mix_bruto.wav",out,SR)
R("ffmpeg","-v","error","-y","-i","mix_bruto.wav","-af","loudnorm=I=-14:TP=-1.5:LRA=9","-ar",str(SR),"mix.wav")
R("ffmpeg","-v","error","-y","-i","video.mp4","-i","mix.wav","-map","0:v","-map","1:a","-c:v","copy","-c:a","aac","-b:a","256k","-shortest","-movflags","+faststart","um_plano_so.mp4")
json.dump(marcas,open("marcas.json","w")); print(marcas, T)
