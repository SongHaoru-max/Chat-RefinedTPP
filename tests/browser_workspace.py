"""Optional integration test. Run with Playwright installed against a private test server.
Use REFINEDTPP_TEST_PYTHON for the server and REFINEDTPP_BROWSER for Chromium.
No local user data, network model, API keys or experimental files are needed.
"""
from pathlib import Path
from playwright.sync_api import sync_playwright
import os,sys,time,sqlite3,tempfile,subprocess,secrets,urllib.request,uuid,socket

APP=Path(__file__).resolve().parents[1]
def main():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        port=listener.getsockname()[1]
    url='http://127.0.0.1:'+str(port)
    with tempfile.TemporaryDirectory() as db:
        proc=subprocess.Popen([os.environ.get('REFINEDTPP_TEST_PYTHON',sys.executable),'-m','uvicorn','backend.app:app','--host','127.0.0.1','--port',str(port),'--log-level','error'],cwd=APP,env={**os.environ,'REFINEDTPP_DATA_DIR':db,'REFINEDTPP_ENABLE_LLM':'0','REFINEDTPP_ONLINE_LOOKUPS':'0','PYTHONDONTWRITEBYTECODE':'1'})
        try:
            for _ in range(160):
                if proc.poll()!=None: raise RuntimeError('server not available')
                try:
                    if urllib.request.urlopen(url+'/api/health').status==200:break
                except Exception: time.sleep(.2)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.getenv('REFINEDTPP_BROWSER'),headless=True,args=['--disable-dev-shm-usage','--disable-gpu'])
                c=browser.new_context(viewport={'width':1440,'height':960},reduced_motion='reduce')
                def post(path,data):
                    a=c.request.post(url+'/api'+path,data=data,headers={'X-Requested-With':'RefinedTPP'})
                    assert a.ok,a.status
                    return a.json()
                post('/auth/signup',dict(email='test@example.org',password=secrets.token_urlsafe(16)))
                tasks={}
                for b in ('P2','G2'):
                    tid=post('/tasks',dict(branch=b,name=b+' Switch'))['id']
                    ids=[uuid.uuid4().hex for _ in range(2)]
                    tasks[b]=(tid,ids)
                    with sqlite3.connect(Path(db)/'platform.sqlite3') as con:
                        uid=con.execute('SELECT id FROM users').fetchone()[0]
                        for i,rid in enumerate(ids):
                            (Path(db)/'runs'/rid).mkdir(parents=True)
                            con.execute("INSERT INTO runs(id,task_id,user_id,status,created,analysis_status,report_status) VALUES (?,?,?,'succeeded',?,'succeeded','succeeded')",(rid,tid,uid,time.time()-i))
                p=c.new_page()
                p.set_default_timeout(14000)
                errors=[]
                p.on('pageerror',lambda e:errors.append(str(e)))
                p.add_init_script("""const original=window.fetch;
                  window.gates={};
                  window.gate=(key,pattern,method,side)=>{let resume;const promise=new Promise(r=>resume=r);window.gates[key]={pattern,method,promise,resume,side}};
                  window.fetch=async(path,opt={})=>{
                    const g=Object.values(window.gates).find(g=>!g.used && path===g.pattern && (opt.method||'GET')===g.method);
                    if(g){g.used=true;if(g.side==='before')await g.promise;}
                    const r=await original(path,opt);
                    if(g){g.arrived=true;if(g.side==='after')await g.promise;}
                    return r
                  };""")
                p.goto(url)
                p.get_by_text('Start analysis →',exact=True).click()
                p.wait_for_selector('.welcome .thinking-orb canvas')
                button=lambda b:p.locator('.task-open').filter(has_text=b+' Switch')
                tab=lambda name:p.locator('.drawer-tabs button').filter(has_text=name).click()
                loc=p.locator
                def gate(k,path,method='GET',side='after'):
                    p.evaluate('args=>window.gate(...args)',[k,path,method,side])
                def release(k):p.evaluate('k=>window.gates[k].resume()',k)
                def awaitgate(k,phase='arrived'):p.wait_for_function('(a)=>!!window.gates[a[0]][a[1]]',arg=[k,phase])
                def active(b):
                    p.wait_for_function('(b)=>!document.querySelector(".work-main").inert && document.querySelector(".assistant-heading")?.textContent.includes("Branch "+b)',arg=b)
                def checkrun(rid):
                    p.wait_for_function('(s)=>document.querySelector(".report-actions h3")?.textContent.includes(s)',arg=rid[:8])
                    assert loc('.report-actions').count()==loc('.replot-panel').count()==1
                t1,(p1,p2)=tasks['P2'];t2,(g1,g2)=tasks['G2']
                p.route('**/api/runs/' + g1 + '/site-index', lambda route: route.fulfill(json={
                    'rows': [{'id':'SG1', 'label':'test', 'table':'sites', 'line':1,
                              'metric':'FDR_BH', 'delta':'0.11', 'value':'0.01',
                              'candidates':[{'gene':'EGFR','accession':'P00533','site':'N361'}],
                              'hit':True}]}))
                gate('task','/api/tasks/'+t1)
                button('P2').click();awaitgate('task')
                button('G2').click();active('G2')
                release('task');p.wait_for_timeout(160)
                active('G2');tab('Results');checkrun(g1)
                loc('.run-shortcuts').get_by_text('Result overview',exact=True).click()
                metric = loc('.wb-summary th').nth(4)
                metric.wait_for()
                assert metric.inner_text() == 'FDR'
                search = loc('.wb-summary .wb-filters input')
                search.fill('unmatched-gene')
                assert loc('.wb-summary tbody button').count() == 0
                assert metric.inner_text() == 'FDR'
                search.fill('')
                p.keyboard.press('Escape')
                print('PASS empty filter retains the FDR heading')
                gate('run','/api/runs/'+g2)
                history=p.get_by_label('Run history')
                history.select_option(g2);awaitgate('run')
                history.select_option(g1);checkrun(g1);release('run')
                p.wait_for_timeout(200);checkrun(g1)
                print('PASS out-of-order task and run reads')
                gate('chat','/api/tasks/'+t2+'/chat/stream','POST','before')
                question='What is the CV threshold on my current run?'
                loc('.composer textarea').fill(question);loc('.composer button').last.click()
                awaitgate('chat','used');loc('.wb-activity.is-live').wait_for()
                history.select_option(g2);checkrun(g2)
                assert 'another run' in loc('.wb-activity summary').text_content()
                button('P2').click();active('P2')
                assert not loc('.wb-activity.is-live').count()
                tab('Results');checkrun(p1)
                release('chat');awaitgate('chat');p.wait_for_timeout(600)
                active('P2');checkrun(p1);assert question not in loc('.messages').text_content()
                button('G2').click();active('G2')
                loc('.wb-activity.is-done').wait_for()
                assert loc('.messages').text_content().count(question)==1
                print('PASS turn scope, late completion, restored activity and messages')
                tab('Results');checkrun(g1)
                gate('save','/api/runs/'+g1+'/notebook','POST','before')
                def edit():
                    loc('.run-shortcuts').get_by_text('Custom report',exact=True).click()
                    title=p.get_by_label('Title',exact=True);title.wait_for()
                    return title
                edit().fill('Queued revision');awaitgate('save','used')
                p.keyboard.press('Escape')
                history.select_option(g2);checkrun(g2)
                assert edit().input_value()==''
                p.keyboard.press('Escape')
                history.select_option(g1);checkrun(g1)
                title=edit()
                assert title.input_value()=='Queued revision'
                title.fill('Latest revision');release('save')
                p.wait_for_function('()=>document.querySelector(".wb-builder .wb-toolrow")?.textContent.includes("Saved")')
                assert c.request.get(url+'/api/runs/'+g1+'/notebook').json()['content']['title']=='Latest revision'
                assert c.request.get(url+'/api/runs/'+g2+'/notebook').json()['content'] is None
                p.keyboard.press('Escape')
                print('PASS pending draft switch, isolation and serialized saves')
                # Hold the HTTP acknowledgement past a task change. A real
                # rebuild is covered by test-dom, so no worker is needed here.
                endpoint='/api/runs/'+g1+'/report'
                calls=[]
                def acknowledge(route):
                    calls.append(route.request.method)
                    route.fulfill(status=200,json={'status':'queued'})
                p.route('**'+endpoint,acknowledge)
                gate('report',endpoint,'POST','after')
                loc('.report-actions').get_by_text('Rebuild factual report only').click()
                awaitgate('report')
                button('P2').click();active('P2');tab('Results');checkrun(p1)
                release('report');p.wait_for_timeout(400)
                checkrun(p1)
                assert calls==['POST'] and g1[:8] not in loc('.drawer').text_content()
                print('PASS late report response cannot overwrite a different task')
                # A saved turn must not be resent if loading its transcript fails.
                detail='**/api/tasks/'+t1
                p.route(detail,lambda route: route.fulfill(status=503,json={'detail':'temporary'}),times=1)
                q2='What is the CV threshold after switching back?'
                loc('.composer textarea').fill(q2);loc('.composer button').last.click()
                retry=p.get_by_text('Refresh conversation',exact=True)
                retry.wait_for()
                assert not p.get_by_text('Retry message',exact=True).count()
                retry.click()
                loc('.messages').get_by_text(q2,exact=True).wait_for()
                assert len([m for m in c.request.get(url+'/api/tasks/'+t1).json()['messages'] if m['content']==q2])==1
                print('PASS saved-turn recovery without a second model submission')
                assert not errors,errors
                browser.close()
        finally:
            proc.terminate();proc.wait(timeout=25)

if __name__=='__main__':main()

