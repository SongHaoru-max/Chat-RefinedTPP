"""Bounded LangGraph turn orchestration; persistent facts are owned by app storage.
No graph node can launch a pipeline. All execution requires a separate reviewed ticket.
"""
import re
from typing import TypedDict, Any
from langgraph.graph import StateGraph, START, END
from pydantic import BaseModel, ConfigDict, Field

class ExperimentDesign(BaseModel):
    model_config=ConfigDict(extra='forbid')
    analyte: str=Field(default='unknown',pattern='^(unknown|protein|glycosite)$')
    biological_replicates: int|None=Field(default=None,ge=1,le=100)
    notes: str=Field(default='',max_length=4000)
    unsupported: bool=False
    protein_samples: dict[str,str]=Field(default_factory=dict)
    peptide_samples: dict[str,str]=Field(default_factory=dict)
    fact_sources: dict[str,str]=Field(default_factory=dict)

def extract_facts(text, previous=None):
    facts=ExperimentDesign.model_validate(previous or {}).model_dump()
    lower=text.lower()
    # Negated branch names and negative run instructions are not positive facts.
    cleaned=re.sub(r'(?:不是|不要|并非|not\s+)(?:p1|g1|p2|g2)', '',lower)
    glyco=bool(re.search(r'(?<![a-z0-9])g2(?![a-z0-9])|糖基化位点|糖肽|glycosite|glycopeptide|site group',cleaned))
    protein=bool(re.search(r'(?<![a-z0-9])p2(?![a-z0-9])|完整蛋白组|全蛋白组|(?:whole|bulk)[ .-]proteome',cleaned))
    if glyco != protein:facts['analyte']='glycosite' if glyco else 'protein'
    found=re.search(r'(\d+|three|two|one|三|两|二|一)\s*(?:个\s*)?(?:生物学重复|生物重复|bio(?:logical)?\s+replicates?)',lower)
    if found:
        value=found.group(1);facts['biological_replicates']=int(value) if value.isdigit() else {'三':3,'两':2,'二':2,'一':1,'three':3,'two':2,'one':1}[value]
    unsupported_text=re.sub(r'(?:不是|不要|并非|not\s+)(?:p1|g1)', '',lower)
    if re.search(r'(?:更正|纠正|改为|实际|correction|actually)',lower) and facts.get('biological_replicates')==3 and re.search(r'(?<![a-z0-9])(?:p2|g2)(?![a-z0-9])',cleaned):facts['unsupported']=False
    facts['unsupported']=bool(re.search(r'(?<![a-z0-9])(?:p1|g1)(?![a-z0-9])|single.run|单次实验|单个生物学重复',unsupported_text)) or facts.get('unsupported',False)
    mappings=suggested_mapping(text)
    if mappings:
        slot='peptide_samples' if re.search(r'peptide|肽段|糖肽',lower) else 'protein_samples'
        facts[slot].update(mappings);facts['fact_sources'][slot]='Explicit user Sample assignments; not applied to Parameters.'
    if glyco!=protein:facts['fact_sources']['analyte']='Explicit user statement'
    if found:facts['fact_sources']['biological_replicates']='Explicit user statement'
    facts['notes']=(facts['notes']+'\n'+text.strip()).strip()[-4000:]
    return ExperimentDesign.model_validate(facts).model_dump()

def suggested_mapping(text):
    # Only explicit Sample N assignments. Never guess mappings from column positions.
    pairs=re.findall(r'(?i)sample\s*(\d+)\s*(?:才是|更正为|改为|应该是|是|为|=|:|：|对应|\bis actually\b|\bshould be\b|\bis\b)\s*([A-Za-z0-9][A-Za-z0-9 _.\-]{0,59}?)(?=\s*(?:[,，;；\n]|(?:以及|及|和)?\s*sample\s*\d+)|$)',text.strip())
    return {n:v.strip().rstrip('.') for n,v in pairs}

def assess(design, branch=None, files=None, config=None):
    files=files or {};config=config or {};issues=[];questions=[];reasons=[]
    recommendation=None
    if design.get('analyte')=='glycosite':recommendation='G2';reasons.append('The described target is N-glycosite Site Groups.')
    elif design.get('analyte')=='protein':recommendation='P2';reasons.append('The described target is whole-proteome treatment effects relative to Vehicle.')
    if 'peptide' in files:
        if recommendation=='P2':issues.append('A whole-proteome target conflicts with an enriched peptide upload. Check the analysis target.')
        else:recommendation='G2';reasons.append('Enriched peptide evidence suggests G2; matched protein CSV and FASTA are also required.')
    if design.get('unsupported'):issues.append('P1/G1 or single-run designs are not supported here. Correct the design before choosing P2/G2.')
    if design.get('biological_replicates') not in (None,3):issues.append('P2/G2 require three matched biological replicates; reporter channels are not independent replicates.')
    elif design.get('biological_replicates') is None:questions.append('Confirm three matched biological replicates with pairs 129/126, 130/127 and 131/128.')
    if recommendation is None:questions.append('Is the target whole-proteome treatment effects (P2) or N-glycosite Site Groups relative to matched protein references (G2)?')
    if branch and recommendation and recommendation!=branch:issues.append(f'This task uses {branch}, but the design suggests {recommendation}. Review the branch and create a new task if needed.')
    chosen=branch or recommendation
    if chosen and branch:
        required=['protein'] if chosen=='P2' else ['protein','peptide','fasta']
        questions.extend(f'Upload the {slot} file in this task.' for slot in required if slot not in files)
    for slot in ('protein','peptide'):
        if slot in files:
            ids=[s['id'] for s in files[slot].get('inspection',{}).get('samples',[])]
            if any(not config.get(slot+'_samples',{}).get(i) for i in ids):questions.append(f'Name the condition for every Sample in the {slot} file.')
    return {'recommendation':recommendation,'reasons':reasons,'issues':issues,'questions':questions,
            'fixed_pairing':['BR1 129/126','BR2 130/127','BR3 131/128'],
            'suggested_protein_mapping':design.get('protein_samples') or suggested_mapping(design.get('notes','')),
            'scope':'Design recommendation only. No branch, parameter or statistical route is changed automatically.'}

class Turn(TypedDict,total=False):
    text:str
    design:dict
    context:dict
    intent:str
    assessment:dict
    answer:str
    trace:list
    provider:Any
    validator:Any
    emit:Any

def record(state,name):
    if state.get('emit'):state['emit']({'type':'agent_state','name':name})
    return state.get('trace',[])+[name]

def plan(state):
    text=state['text'].lower()
    negated=bool(re.search(r'不要.{0,8}(?:运行|分析|执行)|不(?:用|要|必)运行|先别|暂不|do not (?:run|launch)|don.t (?:run|launch)',text))
    requested=bool(re.search(r'开始分析|执行分析|启动分析|运行分析|现在运行|请运行|^运行$|\b(?:run|launch|start) (?:the )?analysis\b|\bprepare (?:a |the )?run\b|^run$',text))
    intent='run_review' if requested and not negated else 'validation' if re.search(r'检查输入|校验|validate|preflight',text) else 'results' if re.search(r'结果|报告|图|result|report|figure|hit|top25|selected run|this run',text) else 'design'
    return {'intent':intent,'trace':record(state,'Understand request')}

def collect(state):
    facts=extract_facts(state['text'],state.get('design'))
    context=state['context'];assessment=assess(facts,context.get('branch'),context.get('input_files'),context.get('saved_config'))
    return {'design':facts,'assessment':assessment,'trace':record(state,'Check experimental design')}

def inspect(state):
    context={**state['context'],'experiment_design':state['design'],'design_assessment':state['assessment'],'requested_action':state['intent']}
    if state['intent'] in ('validation','run_review') and state.get('validator'):
        context['preflight']=state['validator']()
    return {'context':context,'trace':record(state,'Read scoped evidence')}

def reply(state):
    answer,tools=state['provider'](state)
    return {'answer':answer,'trace':record(state,'Compose grounded reply')+tools}

def build_graph():
    graph=StateGraph(Turn)
    for name,fn in [('plan',plan),('collect_design',collect),('inspect_evidence',inspect),('reply',reply)]:graph.add_node(name,fn)
    graph.add_edge(START,'plan');graph.add_edge('plan','collect_design');graph.add_edge('collect_design','inspect_evidence');graph.add_edge('inspect_evidence','reply');graph.add_edge('reply',END)
    return graph.compile()
GRAPH=build_graph()

def run_turn(text,design,context,provider,validator=None,emit=None):
    return GRAPH.invoke({'text':text,'design':design,'context':context,'provider':provider,'validator':validator,'emit':emit,'trace':[]},{'recursion_limit':8})
