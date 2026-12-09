"""Draws docs/assets/banner-platform.png. Usage: python make_banner.py OUT.png"""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt, numpy as np, sys
from matplotlib.patches import FancyBboxPatch, Circle, FancyArrowPatch
out=sys.argv[1]
W,H=12.8,3.8
fig=plt.figure(figsize=(W,H),dpi=200); ax=fig.add_axes([0,0,1,1]); ax.set_xlim(0,W); ax.set_ylim(0,H); ax.axis("off")
BG="#f7f9fc"; INK="#0f1f35"; MUTED="#5b6b80"; LINE="#dfe6ef"
TEAL="#0f9488"; RED="#d6455d"; AMBER="#c9821a"; BLUE="#2f6fd6"; VIOLET="#6d5bd0"
g=np.linspace(0,1,512)[None,:]
ax.imshow(np.dstack([np.full((2,512),c) for c in (0.969,0.976,0.988)]), extent=(0,W,0,H), aspect="auto", zorder=0)
grad=np.zeros((2,512,4)); grad[...,0]=0.18; grad[...,1]=0.44; grad[...,2]=0.84; grad[...,3]=0.10*g**1.6
ax.imshow(grad, extent=(0,W,0,H), aspect="auto", zorder=0)
for x in np.arange(8.5,12.7,0.28):
    for y in np.arange(0.3,3.6,0.28):
        ax.add_patch(Circle((x,y),0.012,color="#c9d4e3",zorder=1))
for i,c in enumerate([BLUE,TEAL,AMBER,VIOLET]):
    ax.add_patch(plt.Rectangle((i*W/4,H-0.06),W/4,0.06,color=c,zorder=2))
ax.text(0.62,3.08,"SIGMA  ·  DETECTION ENGINEERING  ·  FORMAL VERIFICATION",color=BLUE,fontsize=9.5,weight="bold",family="DejaVu Sans",zorder=3)
ax.text(0.6,2.36,"RuleProof",color=INK,fontsize=40,weight="bold",family="DejaVu Sans",zorder=3)
ax.text(0.6,1.86,"Proofs, not guesses, for Sigma detection rules",color=INK,fontsize=17,family="DejaVu Sans",zorder=3)
ax.text(0.6,1.48,"every possible event  ·  every rule edit  ·  every obfuscation  ·  checkable certificates",color=MUTED,fontsize=11,family="DejaVu Sans",zorder=3)
chips=[("10,415","SigmaHQ rule edits\nanalysed",BLUE),("80.6%","of detection-changing\nedits given a verdict",TEAL),("457/581","command-line units\nevadable by obfuscation",RED),("Coq","proved certificate\ncheckers, no axioms",VIOLET)]
x=0.6
for big,small,c in chips:
    w=1.72
    ax.add_patch(FancyBboxPatch((x+0.03,0.25),w,0.92,boxstyle="round,pad=0.0,rounding_size=0.12",fc="#d9e1ec",ec="none",alpha=0.55,zorder=3))
    ax.add_patch(FancyBboxPatch((x,0.29),w,0.92,boxstyle="round,pad=0.0,rounding_size=0.12",fc="white",ec=LINE,lw=1,zorder=4))
    ax.add_patch(FancyBboxPatch((x,0.29),0.07,0.92,boxstyle="round,pad=0.0,rounding_size=0.03",fc=c,ec="none",zorder=5))
    ax.text(x+0.22,0.92,big,color=c,fontsize=15.5,weight="bold",family="DejaVu Sans",va="center",zorder=6)
    ax.text(x+0.22,0.53,small,color=MUTED,fontsize=7.6,family="DejaVu Sans",va="center",linespacing=1.15,zorder=6)
    x+=w+0.18
def card(x,y,w,h,title,sub,ec,mono=True):
    ax.add_patch(FancyBboxPatch((x+0.03,y-0.04),w,h,boxstyle="round,pad=0.0,rounding_size=0.1",fc="#d9e1ec",ec="none",alpha=0.55,zorder=4))
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.0,rounding_size=0.1",fc="white",ec=ec,lw=1.4,zorder=5))
    ax.text(x+w/2,y+h*0.64,title,ha="center",va="center",color=INK,fontsize=8.8,weight="bold",family="DejaVu Sans Mono" if mono else "DejaVu Sans",zorder=6)
    ax.text(x+w/2,y+h*0.27,sub,ha="center",va="center",color=MUTED,fontsize=7.2,family="DejaVu Sans",zorder=6)
def arrow(x0,y0,x1,y1,c=MUTED):
    ax.add_patch(FancyArrowPatch((x0,y0),(x1,y1),arrowstyle="-|>",mutation_scale=11,color=c,lw=1.3,zorder=4,shrinkA=0,shrinkB=0))
def pill(x,y,txt,c,fc):
    ax.add_patch(FancyBboxPatch((x,y),1.46,0.38,boxstyle="round,pad=0.0,rounding_size=0.19",fc=fc,ec=c,lw=1.3,zorder=5))
    ax.text(x+0.73,y+0.19,txt,ha="center",va="center",color=c,fontsize=8.6,weight="bold",family="DejaVu Sans",zorder=6)
# row 1: rule edit -> verdict
ax.text(8.62,3.2,"WHAT DID THIS EDIT CHANGE?",color=BLUE,fontsize=7.6,weight="bold",family="DejaVu Sans",zorder=6)
card(8.6,2.25,1.75,0.78,"v1  →  v2","a rule edit",LINE)
arrow(10.35,2.64,10.75,2.64,BLUE)
pill(10.8,2.68,"NARROWED",BLUE,"#eaf1fc")
ax.text(11.53,2.42,"+ the lost event, replayed",ha="center",color=MUTED,fontsize=7.2,family="DejaVu Sans",zorder=6)
# row 2: obfuscation -> certified
ax.text(8.62,1.66,"CAN AN ATTACKER EVADE IT?",color=TEAL,fontsize=7.6,weight="bold",family="DejaVu Sans",zorder=6)
card(8.6,0.7,1.75,0.78,"lo^ot · l\"oot","obfuscations",LINE)
arrow(10.35,1.09,10.75,1.09,TEAL)
pill(10.8,1.13,"✓ CERTIFIED",TEAL,"#e7f6f4")
ax.text(11.53,0.87,"robust, or the least repair",ha="center",color=MUTED,fontsize=7.2,family="DejaVu Sans",zorder=6)
fig.savefig(out,facecolor=BG)
