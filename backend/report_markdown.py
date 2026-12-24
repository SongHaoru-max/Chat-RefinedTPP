"""Small, escaped report Markdown renderer; raw HTML and arbitrary links stay text.
Supports headings, paragraphs, lists, block quotes, code fences and pipe tables.
Only known evidence IDs become links, to anchors inside this report.
"""
import html
import re


def render_markdown(text, evidence_ids):
    def inline(value):
        tokens=[]
        def code(match):
            tokens.append('<code>'+html.escape(match.group(1))+'</code>')
            return '\x00'+str(len(tokens)-1)+'\x00'
        value=re.sub(r'`([^`]+)`',code,value.replace('\x00',''))
        value=html.escape(value)
        value=re.sub(r'\*\*([^*]+)\*\*',r'<strong>\1</strong>',value)
        value=re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)',r'<em>\1</em>',value)
        value=re.sub(r'\[(E\d+)\]',lambda m:'<a href="#'+m[1]+'">['+m[1]+']</a>' if m[1] in evidence_ids else m[0],value)
        return re.sub(r'\x00(\d+)\x00',lambda m:tokens[int(m[1])],value)
    def cells(line):return [inline(v.strip()) for v in line.strip().strip('|').split('|')]
    def separator(line):return bool(re.fullmatch(r'\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*',line))
    lines=text.splitlines();out=[];i=0
    while i<len(lines):
        line=lines[i];trim=line.strip()
        if not trim:i+=1;continue
        if trim.startswith('```'):
            block=[];i+=1
            while i<len(lines) and not lines[i].strip().startswith('```'):block.append(lines[i]);i+=1
            out.append('<pre><code>'+html.escape('\n'.join(block))+'</code></pre>');i+=1;continue
        if i+1<len(lines) and '|' in line and separator(lines[i+1]):
            headers=cells(line);i+=2;rows=[]
            while i<len(lines) and '|' in lines[i] and lines[i].strip():
                row=cells(lines[i]);rows.append('<tr>'+''.join('<td>'+v+'</td>' for v in (row+['']*len(headers))[:len(headers)])+'</tr>');i+=1
            out.append('<div class="table-wrap"><table><thead><tr>'+''.join('<th>'+v+'</th>' for v in headers)+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div>');continue
        heading=re.match(r'^\s{0,3}(#{1,6})\s+(.+)$',line)
        if heading:
            level=str(len(heading[1]));out.append('<h'+level+'>'+inline(heading[2])+'</h'+level+'>');i+=1;continue
        item=re.match(r'^\s*(?:([-+*])|\d+[.)])\s+(.+)$',line)
        if item:
            tag='ul' if item[1] else 'ol';items=[]
            while i<len(lines):
                match=re.match(r'^\s*(?:([-+*])|\d+[.)])\s+(.+)$',lines[i])
                if not match or ('ul' if match[1] else 'ol')!=tag:break
                items.append('<li>'+inline(match[2])+'</li>');i+=1
            out.append('<'+tag+'>'+''.join(items)+'</'+tag+'>');continue
        if trim.startswith('>'):
            out.append('<blockquote>'+inline(trim[1:].strip())+'</blockquote>');i+=1;continue
        out.append('<p>'+inline(line)+'</p>');i+=1
    return ''.join(out)
