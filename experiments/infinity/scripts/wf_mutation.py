import sys, random, collections, copy
sys.argv=['x']; sys.path.insert(0,'.')
import wf_bruteforce as W
from ruleproof import pcert, universal as uv
from ruleproof.charset import CharSet
import certify, exp_certify as ec
import os
SP=os.environ.get('RULEPROOF_WORK', 'work')  # scratch directory holding ext/ and the v3 snapshot
ec.load(SP+"/ext/sigma/rules/windows/process_creation", SP+"/ext/argfuscator/models")
plan=[t for t in ec.plan(SP+'/v3_snapshot.jsonl','robust') if t[3]=='trimmed']
tgt,word=W.flip_arrays(); rnd=random.Random(1); C=collections.Counter()
for key,tool,pidx,dom,_,_ in plan[:3]:
    rule=ec.G['rules'][key]; prof=ec._profile(tool,pidx); stages=certify.stage_sfts(prof,tool,dom)
    Lv=uv.language(next(iter(uv.phi_groups(rule))).phi)
    sets,singles,flip=certify.charsets(stages,[Lv]); P=pcert.Partition(sets,singles,flip)
    st=[("restrict",Lv)]+[o for _,o in stages]
    for trial in range(15):
        cl=[CharSet(c.iv) for c in P.classes]
        # move one random code point of a random multi-point class into another class
        a=rnd.choice([i for i,c in enumerate(cl) if sum(h-l+1 for l,h in c.iv)>1]); b=rnd.randrange(len(cl))
        if a==b: continue
        lo,hi=rnd.choice(cl[a].iv); cp=rnd.randint(lo,hi)
        from ruleproof.sfa import cs_minus, cs_or
        cl[a]=cs_minus(cl[a],CharSet([(cp,cp)])); cl[b]=cs_or(cl[b],CharSet([(cp,cp)]))
        Q=copy.copy(P); Q._set(cl) if hasattr(Q,'_set') else None
        try: pcert.check_wf(Q,st); r1='pass'
        except pcert.WFError: r1='reject'
        try: W.check(Q,st,tgt,word); r2='pass'
        except W.BFError: r2='reject'
        C[(r1,r2)]+=1
print(C)
