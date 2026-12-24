"""Regression cases for shared workspace, report queue and G2 views."""
import json
import threading
import time
import numpy as np
import pandas as pd
import pytest
from test_v041 import ready, state, terminal
from test_platform import HEADERS, module


def test_live_turn_scoped_and_cleaned(ready, monkeypatch):
    c, tid, rid, _, _, _ = ready
    user=c.get('/api/me').json()
    entered=threading.Event()
    resume=threading.Event()
    secret="UNEXPOSED_SENTENCE"
    def respond(tid,body,user,emit):
        emit({'type':'tool','name':'read_result_table'})
        emit({'type':'delta','text':secret})
        entered.set()
        assert resume.wait(10)
        return {'tools':[]}
    monkeypatch.setattr(module,'_chat_impl',respond)
    body=module.ChatMessage(text=secret,run_id=rid)
    worker=threading.Thread(target=module.chat_impl,args=(tid,body,user,lambda event:None))
    worker.start()
    try:
        assert entered.wait(5)
        task=c.get('/api/tasks/'+tid).json()
        turn=task['active_turn']
        assert turn['scope']==rid and turn['phase']=='composing'
        assert turn['steps']==['read_result_table']
        assert secret not in json.dumps(turn)
        assert c.patch('/api/tasks/'+tid,json={'deleted':True},headers=HEADERS).status_code==409
        assert c.post('/api/tasks/'+tid+'/chat',json={'text':'second','run_id':rid},headers=HEADERS).status_code==409
    finally:
        resume.set()
        worker.join(timeout=10)
    task=c.get('/api/tasks/'+tid).json()
    assert task['active_turn'] is None and task['activity'][rid]['status']=='completed'


@pytest.mark.parametrize('end',['cancelled','failed','timed_out','interrupted'])
def test_auto_figure_refresh_does_not_revive_report(ready,end):
    c,tid,rid,folder,table,add=ready
    uid=c.get('/api/me').json()['id']
    q=module.REPORTS
    with module.LOCK:
        first=q.enqueue(rid,'facts',uid)
        assert q.enqueue(rid,'facts',uid,refresh=True)['id']==first['id']
        if end=='cancelled':
            q.cancel(first['id'])
        else:
            q.write('UPDATE report_jobs SET status=? WHERE id=?',(end,first['id']))
        q.enqueue(rid,'facts',uid,refresh=True)
        assert q.latest(rid)['facts']['status']==end
        assert len(q.query('SELECT * FROM report_jobs WHERE run_id=?',(rid,)))==1
        manual=q.enqueue(rid,'facts',uid)
        assert manual['id']!=first['id']
        q.cancel(manual['id'])


def test_failed_worker_setup_leaves_queue_available(ready,monkeypatch):
    c,tid,rid,folder,table,add=ready
    url='/api/runs/'+rid+'/report'
    monkeypatch.setenv("REFINEDTPP_FACT_REPORT_TIMEOUT","invalid")
    assert c.post(url,headers=HEADERS).status_code==200
    assert terminal(c,rid)['status']=='failed'
    monkeypatch.setenv("REFINEDTPP_FACT_REPORT_TIMEOUT","30")
    assert c.post(url,headers=HEADERS).status_code==200
    assert terminal(c,rid,seconds=35)['status']=='succeeded'
    assert len(c.get('/api/runs/'+rid).json()['report_versions'])==1


def test_g2_raw_view_keeps_bh_calls_and_preserves_ties():
    from backend.figures import volcano_views, plt
    x=pd.Series([.2,.3,.4,.05])
    raw=pd.Series([.001,.002,.04,.98])
    bh=pd.Series([.004,.004,.05333333,.98])
    flags=pd.Series([True,True,False,False])
    df=pd.DataFrame({'p_value':raw,'FDR_BH':bh})
    old=df.copy()
    def cases(d,bh_mode=True,branch='G2'):
        return list(volcano_views(d,x,bh if bh_mode else raw,flags,branch,bh_mode,'table'))
    try:
        a,b=cases(df)
        assert '2 site groups' in a[2] and 'BH' in b[2]
        ax,other=a[1].axes[0],b[1].axes[0]
        assert len(ax.lines)==2 and len(other.lines)==1
        for j in range(2):
            lhs,rhs=ax.collections[j].get_offsets(),other.collections[j].get_offsets()
            np.testing.assert_allclose(lhs[:,0],rhs[:,0])
            assert len(lhs)==2
        assert np.ptp(ax.collections[1].get_offsets()[:,1])==0
        assert np.ptp(other.collections[1].get_offsets()[:,1])>0
        assert len(cases(df,False))==len(cases(df,True,'P2'))==1
        assert len(cases(df.drop(columns=['p_value'])))==1
        assert len(cases(df.assign(p_value=[np.nan,.1,.4,.5])))==1
        pd.testing.assert_frame_equal(df,old)
    finally:
        plt.close('all')

