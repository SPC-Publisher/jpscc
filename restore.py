from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlencode
from urllib.request import Request, urlopen
from html.parser import HTMLParser
import json
import re

ROOT = Path(__file__).resolve().parent
BASE = 'https://jpscc.samipubco.com/'

def fetch(path, data=None):
    headers = {'User-Agent': 'Mozilla/5.0', 'Referer': BASE}
    if data:
        headers['X-Requested-With'] = 'XMLHttpRequest'
    with urlopen(Request(urljoin(BASE, path), data=data, headers=headers), timeout=25) as response:
        return response.read().decode('utf-8')

class Metadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and attrs.get('name') and attrs.get('content'):
            self.values.setdefault(attrs['name'].lower(), []).append(attrs['content'].strip())

def read_article(entry):
    issue, path = entry
    parser = Metadata()
    parser.feed(fetch(path))
    def get(name):
        return parser.values.get(name, [''])[0]
    fields = 'title journal_title date volume issue firstpage lastpage doi pdf_url abstract issn publisher'.split()
    record = {key: get('citation_' + key) for key in fields}
    record['journal'] = record.pop('journal_title')
    record['pdf'] = record.pop('pdf_url')
    record['date'] = record['date'] or get('citation_publication_date')
    record['authors'] = parser.values.get('citation_author', [])
    record['keywords'] = [k.strip() for k in get('keywords').split(',') if k.strip()]
    record['source'] = urljoin(BASE, path)
    record['source_issue'] = urljoin(BASE, issue)
    record['id'] = re.search(r'\d+', path).group()
    return record

def harvest():
    home = fetch('')
    entries = []
    volumes = re.findall(r'data-handler="loadIssues" data-param_a="(\d+)"', home)
    if not volumes:
        raise RuntimeError('No publisher volumes found')
    for volume in volumes:
        pattern = rf'issue_{volume}_\d+\.html'
        issues = set(re.findall(pattern, home))
        if not issues:
            response = fetch('request/article.ajax', urlencode({'task': 'loadIssues', 'volume': volume}).encode())
            issues = set(re.findall(pattern, response))
        if not issues:
            raise RuntimeError('No issues found for ' + volume)
        for issue in sorted(issues):
            papers = sorted(set(re.findall(r'article_\d+\.html', fetch(issue))))
            if not papers:
                raise RuntimeError('No articles found for ' + issue)
            entries.extend((issue, paper) for paper in papers)
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(read_article, entries))
    output = ROOT / 'data/articles.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Recovered {len(records)} articles')

if __name__ == '__main__':
    harvest()
