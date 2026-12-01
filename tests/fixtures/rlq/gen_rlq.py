"""Generator for the purpose-built 'RLQ' container format (PRIVATE: never shown to inference agents)."""
import struct, zlib, random, sys, json
def varint(n):
    out=bytearray()
    while True:
        b=n&0x7f; n>>=7
        if n: out.append(b|0x80)
        else: out.append(b); return bytes(out)
WORDS="amber ash basalt cedar cobalt dune ember fern flint glacier hazel iris jade kelp lichen moss onyx opal pine quartz reed sage slate tundra umber vale willow yarrow zinc".split()
def mkstr(r,longp):
    if longp and r.random()<longp: n=r.randint(128,400)
    else: n=r.choice([0,1,2,3,5,8,12,20,33,60])
    s=''.join(r.choice(WORDS)[:r.randint(1,6)] for _ in range(max(1,n//4)))
    s=(s*(n//max(1,len(s))+2))[:n] if n else ''
    if r.random()<0.1 and n>3: s=s[:-1]+'é'   # some multibyte
    return s.encode('utf-8')
def pad4(b,base=0):
    return b+bytes((-len(b)) % 4)
def gen(seed, n_str, n_ent, flags, have_link, have_blob, long_p, max_attrs, big_vals=False):
    r=random.Random(seed)
    strs=[mkstr(r,long_p) for _ in range(n_str)]
    S=b''.join(varint(len(s))+s for s in strs)
    ents=b''; 
    for i in range(n_ent):
        na=r.randint(0,max_attrs)
        e=struct.pack('<IHBB', (0xFFFFFFFF if big_vals and i==0 else r.randrange(1<<24)), r.randrange(n_str), r.randrange(6), na)
        for _ in range(na):
            vt=r.randrange(4); k=r.randrange(n_str)
            e+=struct.pack('<HB',k,vt)
            if vt==0: e+=struct.pack('<I', r.randrange(1<<32))
            elif vt==1: e+=struct.pack('<f', r.uniform(-1e4,1e4))
            elif vt==2: e+=struct.pack('<H', r.randrange(n_str))
            else:
                ln=r.choice([0,1,4,9,16]) if not big_vals else 65535 if r.random()<0.02 else r.randrange(30)
                e+=struct.pack('<H',ln)+bytes(r.randrange(256) for _ in range(ln))
        if flags&1: e+=struct.pack('<Q', 1700000000000+r.randrange(10**9))
        ents+=e
    secs=[(1,0,S,n_str),(2,flags>>1&0,ents,n_ent)]
    if have_link:
        nl=r.randint(0,n_ent*2); L=b''.join(struct.pack('<IIB',r.randrange(max(1,n_ent)),r.randrange(max(1,n_ent)),r.randrange(256)) for _ in range(nl))
        secs.append((3,0,L,nl))
    if have_blob:
        nb=r.randint(0,6); B=b''
        for _ in range(nb):
            ln=r.randrange(0,90); B+=pad4(struct.pack('<I',ln)+bytes(r.randrange(256) for _ in range(ln)))
        secs.append((4,0,B,nb))
    r.shuffle(secs)
    body=bytearray(b'\0'*32); dirents=[]
    for tag,sf,data,cnt in secs:
        while len(body)%4: body.append(0)
        off=len(body); body+=data
        dirents.append((tag,sf,off,len(data),cnt))
        # extra alignment gap of 0..8 pad bytes
        body+=bytes(4*r.randint(0,2)) if False else b''
    while len(body)%4: body.append(0)
    dir_off=len(body)
    for t,sf,o,l,c in dirents: body+=struct.pack('<HHIII',t,sf,o,l,c)
    hdr=struct.pack('<4sHHII Q I', b'RLQ\x07',2,flags,len(dirents),dir_off,1700000000000+seed*1000,n_ent)
    hdr+=struct.pack('<I',zlib.crc32(hdr)&0xffffffff)
    assert len(hdr)==32
    body[0:32]=hdr
    body+=struct.pack('<I',zlib.crc32(bytes(body))&0xffffffff)
    return bytes(body)
TRAIN=[ # seed,n_str,n_ent,flags,link,blob,long_p,max_attrs
 (1,6,3,0,0,0,0,2),(2,10,8,1,1,0,0,3),(3,12,15,0,1,1,0,4),(4,20,30,1,0,1,0.0,3),(5,8,5,2,1,1,0,3),
 (6,25,40,3,1,1,0.05,4),(7,5,0,0,0,0,0,0),(8,30,60,1,1,0,0.1,5),(9,15,22,2,0,1,0,3),(10,40,25,3,1,1,0.0,2),
 (11,9,12,0,1,0,0.15,3),(12,18,35,1,0,0,0,4),(13,22,18,3,0,1,0.08,3),(14,12,50,0,1,1,0,5)]
HOLD=[ # larger, shuffled-config, unusual values
 (101,60,200,1,1,1,0.05,5,False),(102,8,2,3,0,0,0.0,1,False),(103,100,350,0,1,1,0.12,6,False),(104,35,120,2,1,0,0.0,4,False),
 (105,50,90,3,0,1,0.2,5,True),(106,12,1,1,1,1,0,0,False),(107,70,400,1,0,0,0.03,5,False),(108,25,45,0,0,0,0.0,3,True),
 (109,45,160,3,1,1,0.1,6,False),(110,6,9,2,0,1,0.0,2,False)]
if __name__=='__main__':
    import os
    os.makedirs('/tmp/val2/ctrl/train',exist_ok=True); os.makedirs('/tmp/val2/private/holdout',exist_ok=True)
    man={}
    for s in TRAIN:
        d=gen(*s); open(f'/tmp/val2/ctrl/train/rlq_{s[0]:03d}.rlq','wb').write(d); man[f'rlq_{s[0]:03d}.rlq']=len(d)
    for s in HOLD:
        d=gen(*s); open(f'/tmp/val2/private/holdout/rlq_{s[0]:03d}.rlq','wb').write(d); man[f'rlq_{s[0]:03d}.rlq']=len(d)
    json.dump(man,open('/tmp/val2/private/manifest.json','w'),indent=1); print(man)
