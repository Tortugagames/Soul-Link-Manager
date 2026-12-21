"""Read-only, local analysis of the already traced Pokémon Y EXP award.

Run while a normal wild battle is open (no need to finish it). Azahar RPC
must be enabled; GDB may stay off. Only program-code neighborhoods are
reported. No ROM/save/lobby modification or remote network traffic.
"""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import socket
import struct
import sys
import time

TITLE=0x0004000000055E00
EXPECTED=0x00717910
SIGNATURE=struct.pack('<III',0xE5848008,0xE59D0000,0xE1A01008)
HOOK=0x00175DB0
HOOK_WORD=0xE1D002B2
TEXT_PAD=(0x0053BEDC,0x0053C000)
BADGES=0x08C6A6A0


def u32(data,pos=0):
    return struct.unpack_from('<I',data,pos)[0]


def hx(word):
    return f'0x{word:08X}'


class RPC:
    def __init__(self):
        self.socket=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        self.socket.settimeout(1.0)
        self.socket.connect(('127.0.0.1',45987))

    def close(self):
        self.socket.close()

    def call(self,kind,a,b):
        if kind not in (1,3,4):
            raise ValueError('Nur Lesen erlaubt')
        ident=secrets.randbits(32)
        self.socket.send(struct.pack('<IIIIII',2,ident,kind,8,a,b))
        reply=self.socket.recv(32784)
        if len(reply)<16 or struct.unpack_from('<IIII',reply)!=(2,ident,kind,len(reply)-16):
            raise ValueError('RPC Antwort ungueltig')
        return reply[16:]

    def select(self):
        data=self.call(3,0,128)
        n=u32(data)
        if n>128 or len(data)!=4+20*n:
            raise ValueError('RPC Prozessliste ungueltig')
        pids=[u32(data,4+20*i) for i in range(n)
              if struct.unpack_from('<Q',data,8+20*i)[0]==TITLE]
        if len(pids)!=1:
            raise ValueError('Bitte genau eine laufende Pokemon-Y-Instanz oeffnen')
        self.call(4,1,pids[0])

    def read(self,a,n):
        if not (0x00100000<=a<a+n<=0x04000000 and 1<=n<=0x4000
                or a==BADGES and n==1):
            raise ValueError('Adresse ausserhalb erlaubtem Diagnosebereich')
        result=self.call(1,a,n)
        if len(result)!=n:
            raise ValueError('RPC Lesefehler')
        return result


def direct_bl(addr,word):
    if word & 0x0F000000 != 0x0B000000 or word>>28==15:
        return None
    d=word&0xffffff
    if d&0x800000:
        d-=1<<24
    return (addr+8+(d<<2))&0xffffffff


def is_code(a):
    return a%4==0 and 0x00100000<=a<0x03ffff00


def find_award(rpc):
    if rpc.read(EXPECTED,len(SIGNATURE))==SIGNATURE:
        return EXPECTED
    # Battle CRO may be relocated between runs. Search a bounded executable
    # interval for the already captured exact instruction triplet.
    lo,hi=0x00600000,0x00900000
    hits=[]
    previous=b''
    for address in range(lo,hi,0x4000):
        data=previous+rpc.read(address,0x4000)
        start=address-len(previous)
        pos=0
        while True:
            i=data.find(SIGNATURE,pos)
            if i<0:break
            candidate=start+i
            if candidate%4==0 and candidate not in hits:
                hits.append(candidate)
            pos=i+4
        previous=data[-(len(SIGNATURE)-4):]
    if len(hits)!=1:
        raise ValueError('Kampf-EP-Funktion nicht eindeutig aktiv. Bitte im wilden Kampf stehen bleiben.')
    return hits[0]


def snapshot(rpc,label,start,end):
    if start%4 or end%4 or not 0<end-start<=0x4000:
        raise ValueError('Ungültiger Codebereich')
    data=rpc.read(start,end-start)
    if not any(data):
        return None
    return {'label':label,'start':hx(start),
            'arm_words':[f'{word:08X}' for word in struct.unpack('<'+'I'*(len(data)//4),data)]}


def inspect(rpc):
    rpc.select()
    if u32(rpc.read(HOOK,4))!=HOOK_WORD:
        raise ValueError('Spielrevision stimmt nicht mit vorheriger Diagnose ueberein.')
    award=find_award(rpc)
    # Large enough to include the full prologue and level-up path preceding
    # the observed store, rather than only the no-level-up branch.
    primary=snapshot(rpc,'award_function',award-0x480,award+0x40)
    todo=[]
    for i,w in enumerate(primary['arm_words']):
        a=int(primary['start'],16)+4*i
        dest=direct_bl(a,int(w,16))
        if dest and is_code(dest):
            todo.append((a,dest,0))
    todo.sort(key=lambda t:abs(t[0]-award))
    sites={}
    inspected={}
    for source,dest,depth in todo:
        if len(inspected)>=48:break
        try:
            head=rpc.read(dest,8)
            thunk=(u32(head)==0xE51FF004)
            target=u32(head,4) if thunk else dest
            if not is_code(target):continue
            sites.setdefault(target,[]).append({'call':hx(source),'branch_target':hx(dest),'resolved_thunk':thunk})
            if target in inspected:continue
            window=snapshot(rpc,'resolved_function',target,target+0xC0)
            if not window:continue
            inspected[target]=window
            if depth==0:
                for i,w in enumerate(window['arm_words'][:32]):
                    a=target+4*i
                    d=direct_bl(a,int(w,16))
                    if d and is_code(d):
                        todo.append((a,d,1))
        except (OSError,ValueError,struct.error):
            continue
    for target,window in inspected.items():
        window['called_from']=sites[target]
    padding=rpc.read(TEXT_PAD[0],TEXT_PAD[1]-TEXT_PAD[0])
    badge=rpc.read(BADGES,1)[0]
    return {'award_store':hx(award),'award_file_offset':0x72910,
            'primary':primary,'resolved_functions':list(inspected.values()),
            'main_text_tail':{'start':hx(TEXT_PAD[0]),'length':len(padding),'all_zero':not any(padding),
                              'sha256':hashlib.sha256(padding).hexdigest()},
            'badge_candidate':{'mask':f'{badge:02X}','count':badge.bit_count()},
            'note':'Observed EXP award code, bounded instruction contexts only. No patch applied.'}


def save_report(report):
    folder=Path(__file__).resolve().parent
    for i in range(100):
        p=folder/f'SLM_LevelCap_AwardInfo_{time.strftime("%Y%m%d-%H%M%S")}_{i:02d}.txt'
        try:
            with p.open('x',encoding='utf-8') as f:
                json.dump(report,f,indent=2)
                f.write('\n')
            return p
        except FileExistsError:continue
    raise OSError('Kein freier Berichtsname')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-pause',action='store_true')
    args=parser.parse_args()
    print('SLM | EP-Vergabe (Nur Lesen) – im wilden Kampf stehen bleiben.')
    print('Kein GDB, keine ROM-Auswahl erforderlich.')
    report={'format':'SLM-levelcap-award-info-1','title_id':f'{TITLE:016X}'}
    rpc=None
    status=0
    try:
        rpc=RPC()
        report['analysis']=inspect(rpc)
        report['status']='captured'
    except (OSError,ValueError,struct.error) as error:
        report['status']='partial'
        report['error']=str(error)
        print('Diagnose nicht abgeschlossen: '+str(error))
        status=1
    finally:
        if rpc:rpc.close()
    print(f'\nBitte diese Textdatei im Chat hochladen:\n{save_report(report)}')
    if not args.no_pause:
        try:input('Enter zum Schliessen ...')
        except (EOFError,KeyboardInterrupt):pass
    return status


if __name__=='__main__':
    sys.exit(main())
