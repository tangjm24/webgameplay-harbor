"""Report the fall-through meaning of simple field comparisons guarding a direct call."""
import re

def comparison_guards(rows,site):
    ops=[s.partition(" ")[2].split(" ; ")[0] for s in rows]
    pcs=[s.partition(" ")[0] for s in rows]
    try:target=pcs.index(site)
    except ValueError:return []
    stack=[];end={};branches=[]
    for i,op in enumerate(ops):
        tag=op.split(" ",1)[0]
        if tag in ("block","loop","if"):stack.append(i)
        elif tag=="end" and stack:end[stack.pop()]=i
        elif tag=="br_if" and i and int(op.split()[1])<len(stack):
            branches.append((i,stack[-1-int(op.split()[1])]))
    inverted={"le":">","lt":">=","ge":"<","gt":"<=","eq":"!=","ne":"=="}
    guards=[]
    for i,start in branches:
        if not (start<i<target<end.get(start,0)) or ops[start].startswith("loop") or i<5:continue
        cmp=re.fullmatch(r"i(32|64)\.(le|lt|ge|gt|eq|ne)(?:_(s|u))?",ops[i-1])
        if not cmp:continue
        operands=[]
        for a in (i-5,i-3):
            base=re.fullmatch(r"local.get (\d+)",ops[a])
            load=re.fullmatch(r"i(?:32|64)\.load (\d+) (\d+)",ops[a+1])
            if base and load:operands.append(dict(local=int(base[1]),field_offset=int(load[2])))
        if len(operands)==2:
            guards.append(dict(compare_pc=pcs[i-1],branch_pc=pcs[i],skip_to=pcs[end[start]],width=int(cmp[1]),signed=cmp[3],lhs=operands[0],rhs=operands[1],necessary_fallthrough=inverted[cmp[2]]))
    return guards

