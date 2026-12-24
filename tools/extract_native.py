"""Development-only extraction of reference statements into inspectable native stages.
Not imported at runtime. Original formulas and statement order are preserved.
"""
import ast
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
STAGES={'P2':['construct_pqes','normalize_rm','filter_cv','assess_normality','infer_significance','write_metadata'],
        'G2':['construct_pqes','normalize_rm','map_peptides','aggregate_sites','resolve_references','calculate_delta','filter_cv','assess_normality','infer_significance','write_metadata']}

class Native(ast.NodeTransformer):
    def __init__(self,names):self.names=names;self.bound=set()
    def visit_Name(self,n):
        if n.id in self.names and n.id not in self.bound:return ast.copy_location(ast.Attribute(ast.Name('state',ast.Load()),n.id,n.ctx),n)
        return n
    def visit_Lambda(self,n):
        old=self.bound;self.bound=old|{a.arg for a in n.args.args};n.body=self.visit(n.body);self.bound=old;return n
    def comp(self,n):
        old=self.bound;self.bound=set(old)
        for gen in n.generators:
            gen.iter=self.visit(gen.iter)
            self.bound|={x.id for x in ast.walk(gen.target) if isinstance(x,ast.Name)}
            gen.ifs=[self.visit(x) for x in gen.ifs]
        for key in ('elt','key','value'):
            if hasattr(n,key):setattr(n,key,self.visit(getattr(n,key)))
        self.bound=old;return n
    visit_ListComp=comp;visit_SetComp=comp;visit_DictComp=comp;visit_GeneratorExp=comp
    def visit_Expr(self,n):
        if isinstance(n.value,ast.Call):
            call=n.value
            if isinstance(call.func,ast.Attribute) and ast.unparse(call.func)=='os.chdir':return None
            if isinstance(call.func,ast.Name) and call.func.id in ('stage','input'):return None
        return self.generic_visit(n)
    def visit_Call(self,n):
        if isinstance(n.func,ast.Name):
            fn=n.func.id
            if fn=='input':
                prompt=ast.unparse(n.args[0]).lower()
                if 'path of tmt quantification protein csv' in prompt:value="str(inputs['protein'])"
                elif 'path of tmt quantification peptide csv' in prompt:value="str(inputs['peptide'])"
                elif 'path to uniprot fasta' in prompt:value="str(inputs['fasta'])"
                elif 'name for sample' in prompt:
                    sample=next(x.value for x in ast.walk(n.args[0]) if isinstance(x,ast.FormattedValue))
                    key='peptide_samples' if 'peptide' in prompt else 'protein_samples'
                    value=f"str(config.{key}[str({ast.unparse(sample)})])"
                elif 'minimum number of unique peptides' in prompt:value='str(config.min_unique_peptides)'
                elif 'cv threshold' in prompt:value='str(config.cv_threshold)'
                elif 'total motif window length' in prompt:value='str(config.motif_length)'
                elif 'peptide sample group to calculate' in prompt:value='str(config.glycosite_group)'
                else:raise ValueError(prompt)
                return self.visit(ast.parse(value,mode='eval').body)
            if fn in ('prompt_yes_no','prompt_float'):
                key={'prompt_yes_no':'apply_bh','prompt_float':'cv_threshold'}[fn]
                return ast.parse('config.'+key,mode='eval').body
            if fn=='define_conditions':
                return self.visit(ast.parse("[{'sample_idx':int(s), 'name':config.protein_samples[str(s)], 'key':make_safe_key(config.protein_samples[str(s)])} for s in sample_order]",mode='eval').body)
            if fn=='pick_vehicle_key':
                return self.visit(ast.parse("next(c['key'] for c in condition_defs if c['name']==config.vehicle)",mode='eval').body)
            if fn=='build_output_dirs':return ast.parse('build_output_dirs(str(output_dir))',mode='eval').body
        return self.generic_visit(n)

def adapt_g2_stage(label, body):
    """Keep the original reference intact while adapting I/O and optional plots."""
    if label == 'map_peptides':
        reads = [node for stmt in body for node in ast.walk(stmt)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                 and node.func.id == 'open' and node.args
                 and isinstance(node.args[0], ast.Name) and node.args[0].id == 'fasta_file']
        read, = reads
        codec, = [kw for kw in read.keywords if kw.arg == 'encoding']
        codec.value = ast.Constant('utf-8-sig')
    if label == 'construct_pqes':
        # Guard only the optional overlap plot. Never skip the following PQE QC.
        parent, = [n for stmt in body for n in ast.walk(stmt) if isinstance(n, ast.If)
                   and n.orelse and isinstance(n.orelse[0], ast.If)
                   and ast.unparse(n.orelse[0].test) == 'from_contents is None or UpSet is None']
        guard, *plot = parent.orelse
        if len(guard.body) != 1 or not isinstance(guard.body[0], ast.Raise) or not plot:
            raise ValueError('Unexpected G2 overlap plot in reference')
        guard.body = ast.parse(
            "import warnings\nwarnings.warn('Optional G2 overlap plot skipped: install upsetplot for more than three protein samples.', RuntimeWarning)"
        ).body
        guard.orelse = plot
        parent.orelse = [guard]


def write_utf8(path, text):
    path.write_text(text, encoding='utf-8', newline='\n')


def main():
 for branch,labels in STAGES.items():
    source=ROOT/'pipelines/original'/f'{branch}.py';tree=ast.parse(source.read_text(encoding='utf-8'))
    def isstage(n):return isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and getattr(n.value.func,'id','')=='stage' and n.value.args and isinstance(n.value.args[0],ast.Constant) and str(n.value.args[0].value).startswith('Stage ')
    first=next(i for i,n in enumerate(tree.body) if isstage(n));prefix=tree.body[:first];workflow=tree.body[first:]
    skip={'prompt_yes_no','prompt_float','prompt_int','define_conditions','pick_vehicle_key'}
    prefix=[n for n in prefix if not isinstance(n,ast.FunctionDef) or n.name not in skip]
    for n in prefix:
        if isinstance(n,ast.FunctionDef) and n.name=='build_output_dirs':
            n.body[0:0]=[]
            for x in ast.walk(n):
                if isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='root' for t in x.targets):x.value=ast.Name('work_dir',ast.Load())
    names={n.id for node in workflow for n in ast.walk(node) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Store)}
    names-={n.name for node in workflow for n in ast.walk(node) if isinstance(n,ast.ExceptHandler)}
    names.discard(None)
    groups=[]
    for n in workflow:
        if isstage(n):groups.append((n.value.args[0].value,[]))
        else:groups[-1][1].append(n)
    folder=ROOT/'pipelines/native'/branch.lower();folder.mkdir(parents=True,exist_ok=True)
    plotting=[n for n in prefix if isinstance(n,ast.FunctionDef) and n.name.startswith('plot_')]
    common=[n for n in prefix if n not in plotting]
    plot_names={n.name for n in plotting}
    for fn in common:
        if isinstance(fn,ast.FunctionDef):
            deps=sorted({x.id for x in ast.walk(fn) if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Load)} & plot_names)
            if deps:fn.body.insert(0,ast.ImportFrom(module='plotting',names=[ast.alias(x) for x in deps],level=1))
    write_utf8(folder/'science.py', '"""Scientific helpers extracted from the unchanged reference; no terminal input."""\n'+ast.unparse(ast.Module(common,[]))+'\n')
    write_utf8(folder/'plotting.py', '"""Reference QC plotting helpers. Publication restyling lives in backend.figures."""\nfrom .science import *\n'+ast.unparse(ast.Module(plotting,[]))+'\n')
    entries=[]
    for label,(title,body) in zip(labels,groups,strict=True):
        if branch == 'G2':
            adapt_g2_stage(label, body)
        body=[v for n in body if (v:=Native(names).visit(n)) is not None]
        fn=ast.FunctionDef(name='execute',args=ast.arguments(posonlyargs=[],args=[ast.arg(x) for x in ('state','config','inputs','output_dir')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=body,decorator_list=[])
        module=ast.fix_missing_locations(ast.Module([fn],[]))
        write_utf8(folder/(label+'.py'), f'"""{title}. Statement order and formulas retained from reference."""\nfrom .science import *\nfrom .plotting import *\n\n'+ast.unparse(module)+'\n')
        entries.append(f'from .{label} import execute as {label}')
    write_utf8(folder/'__init__.py', '\n'.join(entries)+'\n\nSTAGES = [\n'+''.join(f'    ({title!r}, {label}),\n' for label,(title,_) in zip(labels,groups)) + ']\n')
 write_utf8(ROOT/'pipelines/native/__init__.py', '"""Native, noninteractive P2/G2 analysis stages."""\n')
if __name__=='__main__':main()
