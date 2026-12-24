"""Bounded, source-linked task continuity without extra model calls or inferred facts."""
import json
import re
import time

MAX_NOTES=12

def update_memory(db,tid,uid,design):
    # Keep correction/decision excerpts, not old assistant conclusions or result counts.
    rows=db.execute("SELECT id,content FROM messages WHERE task_id=? AND role='user' ORDER BY id DESC LIMIT 200",(tid,)).fetchall()
    notes=[]
    for row in rows:
        text=row['content']
        if re.search(r'更正|纠正|改为|实际|记住|确认|不要|尚未|待确认|correction|actually|instead|remember|confirm|do not|unresolved',text,re.I):
            notes.append({'message_id':row['id'],'text':text[:500]})
            if len(notes)>=MAX_NOTES:break
    summary={'confirmed_design_source':'Current structured design; extracted facts may still need user confirmation.',
             'design':{k:v for k,v in design.items() if k!='notes'},'recent_user_decisions':list(reversed(notes)),
             'scope':'User excerpts and design continuity only. Not authorization or evidence for live counts/status. Current configuration and selected run take precedence.'}
    db.execute('INSERT INTO task_memory(task_id,user_id,summary,updated) VALUES(?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET summary=excluded.summary,updated=excluded.updated',
               (tid,uid,json.dumps(summary,ensure_ascii=False),time.time()))
    return summary

def read_memory(db,tid,uid):
    row=db.execute('SELECT summary,updated FROM task_memory WHERE task_id=? AND user_id=?',(tid,uid)).fetchone()
    return {**json.loads(row['summary']),'updated':row['updated']} if row else None
