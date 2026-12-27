"""Guest-side extraction for live pages. The pinned CDP API has no Markdown command."""

PAGE_MARKDOWN = r"""
(() => {
  const clean = s => s.trim().replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n');
  const block = s => s.trim() ? '\n\n' + s.trim() + '\n\n' : '';
  const escape = s => s.replace(/([\\`*_[\]])/g, '\\$1');
  const link = (label, url) => typeof url === 'string' && url ? '[' + label + '](' + url.replace(/\(/g,'%28').replace(/\)/g,'%29') + ')' : label;
  function walk(n, depth) {
    if (n.nodeType === 3) return escape(n.nodeValue.replace(/\s+/g, ' '));
    if (n.nodeType !== 1) return '';
    const tag = n.tagName.toUpperCase();
    if (/^(SCRIPT|STYLE|TEMPLATE|NOSCRIPT|HEAD)$/.test(tag)) return '';
    const style = getComputedStyle(n);
    if (style.display === 'none' || style.visibility === 'hidden') return '';
    if (depth > 128) return escape(n.innerText || '');
    if (tag === 'BR') return '\n';
    if (tag === 'HR') return block('---');
    if (tag === 'IMG') return '!' + link(escape(n.alt || ''), n.currentSrc || n.src);
    if (tag === 'CODE' || tag === 'PRE') {
      const text = n.textContent;
      const fence = '`'.repeat((text.match(/`+/g) || []).reduce((m,x) => Math.max(m, x.length+1), tag === 'PRE' ? 3 : 1));
      return tag === 'PRE' ? block(fence + '\n' + text.trimEnd() + '\n' + fence) : fence + text + fence;
    }
    const children = Array.from(n.childNodes).map(c => walk(c, depth+1));
    const s = children.join(''), t = s.trim();
    if (/^H[1-6]$/.test(tag)) return block('#'.repeat(Number(tag[1])) + ' ' + t);
    if (tag === 'A') return link(t || escape(n.getAttribute('aria-label') || ''), n.href);
    if (tag === 'STRONG' || tag === 'B') return '**' + t + '**';
    if (tag === 'EM' || tag === 'I') return '*' + t + '*';
    if (tag === 'BLOCKQUOTE') return block(clean(s).replace(/^/gm, '> '));
    if (tag === 'LI') return clean(s).replace(/\n/g, '\n  ');
    if (tag === 'OL' || tag === 'UL') {
      const start = Number(n.getAttribute('start') || 1);
      return block(children.filter(x => x.trim()).map((x,i) => (tag === 'OL' ? (start+i)+'. ' : '- ') + x).join('\n'));
    }
    if (tag === 'TD' || tag === 'TH') return ' ' + t.replace(/\|/g, '\\|').replace(/\n+/g,' ') + ' |';
    if (tag === 'TR') return '|' + s.trimEnd() + '\n';
    if (/^(THEAD|TBODY|TFOOT)$/.test(tag)) return s;
    if (tag === 'TABLE') {
      const rows = t.split('\n').map(x => x.trim()).filter(Boolean);
      const first = n.querySelector('tr');
      if (first) rows.splice(1, 0, '|' + ' --- |'.repeat(first.children.length));
      return block(rows.join('\n'));
    }
    return /^(block|flex|grid|list-item)$/.test(style.display) ? block(s) : s;
  }
  const text = clean(walk(document.body || document.documentElement, 0));
  return text ? text + '\n' : '';
})()
"""
