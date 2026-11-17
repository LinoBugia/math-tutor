#!/usr/bin/env python3
"""Build V3 and its standalone, bilingual review sample with existing packages."""

import html
import json
import subprocess

from explanations import ROOT, build_bytes, read, validate


def sample_bytes():
    symbols = [s for s in read(ROOT / "symbole-v3.json")["symbole"] if s["explanation_format"] == "structured-v1"]
    ranks = {s["symbol_id"]: s["rank"] for s in read(ROOT / "explanation-order-v2.json")["symbols"]}
    symbols.sort(key=lambda s: ranks[s["id"]])
    items = [{"id": s["id"], "locale": loc, "latex": s["latex"], "example": s["explanation_parts"][loc]["example_latex"], "markdown": s["explanation"][loc]} for s in symbols for loc in ("de", "en")]
    result = subprocess.run(["node", str(ROOT / "render_explanations.mjs"), "--css"], input=json.dumps(items), text=True, capture_output=True, check=True)
    rendering = json.loads(result.stdout)
    assert all(item["ok"] for item in rendering["items"]), rendering
    rendered = {(item["id"], item["locale"]): item["html"] for item in rendering["items"]}
    escape = html.escape
    cards = []
    links = []
    markdown = ["# Stichprobe 48 — 25 Symbolerklärungen", "Fachliche Abnahme durch Lino offen. Je Symbol stehen Deutsch und Englisch vollständig untereinander."]
    for number, symbol in enumerate(symbols, 1):
        key = symbol["id"]
        links.append(f'<a href="#{key}">{number:02d} · {escape(symbol["label"]["de"])}</a>')
        columns = []
        for loc, language in (("de", "Deutsch"), ("en", "English")):
            columns.append(f'<div class="translation" lang="{loc}"><div class="language">{language}</div><h3>{escape(symbol["label"][loc])}</h3>{rendered[key, loc]}</div>')
            markdown.extend([f'## {number:02d} · {symbol["label"][loc]} ({loc})', symbol["explanation"][loc]])
        cards.append(f'<section id="{key}"><div class="card-number">{number:02d} / 25 · Platz {ranks[key]} in der Schreibreihenfolge</div><div class="translations">{"".join(columns)}</div></section>')
    css = """
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:#f5f3ec;color:#202d36;font:17px/1.65 Georgia,serif}
header,main,nav{max-width:1180px;margin:auto;padding:32px}header{padding-top:64px;padding-bottom:12px}h1{font-size:42px;line-height:1.14;font-weight:normal;margin:16px 0}header p{max-width:780px}
.eyebrow,.language,.card-number,nav{font:13px/1.5 system-ui,sans-serif;letter-spacing:.04em}.eyebrow,.language{color:#346760}.notice{border-left:3px solid #be9855;padding:8px 16px;background:#efe8d8}
nav{display:grid;grid-template-columns:repeat(3,1fr);gap:8px 20px}a{color:#346760;text-decoration:none}a:hover{text-decoration:underline}
section{scroll-margin-top:20px;background:white;border:1px solid #dddcd5;border-radius:12px;margin:0 0 28px;padding:26px 30px}.card-number{color:#67777c;border-bottom:1px solid #e6e8e4;padding-bottom:16px;margin-bottom:22px}
.translations{display:grid;grid-template-columns:1fr 1fr;gap:40px}.translation{min-width:0}.translation+ .translation{border-left:1px solid #e6e8e4;padding-left:32px}h3{font:600 22px/1.3 system-ui,sans-serif;margin:8px 0 20px}p{margin:0 0 18px}strong{font-weight:700}.katex-display{overflow-x:auto;overflow-y:hidden;padding:12px 0;margin:8px 0 22px}.catalog-markdown>p:last-child{font-size:14px;color:#5c6e71;border-top:1px solid #eee;padding-top:14px}.catalog-markdown>p:first-child{font-size:19px;line-height:1.45}
@media(max-width:760px){header,main,nav{padding:20px}h1{font-size:32px}nav{grid-template-columns:1fr 1fr;font-size:12px}.translations{grid-template-columns:1fr;gap:24px}.translation+.translation{padding:24px 0 0;border-left:0;border-top:1px solid #ddd}section{padding:22px 20px}body{font-size:16px}}
@media print{body{background:white}header,main{padding:0}nav{display:none}section{break-inside:avoid;border-radius:0}.translations{gap:24px}.katex-display{overflow:visible}}
"""
    document = ('<!doctype html><html lang="de"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                '<title>Stichprobe 48 · 25 Symbolerklärungen</title><style>' + rendering["css"] + css + '</style><body><header>'
                '<div class="eyebrow">AI MATH TUTOR · AUFTRAG 48 · 21.09.2026</div><h1>25 Zeichen.<br>Eine Form zum Nachschlagen.</h1>'
                '<p>Deutsch und Englisch stehen nebeneinander. Jede Erklärung beginnt einfach, liest das Zeichen im Zusammenhang vor und zeigt ein gesetztes Beispiel.</p>'
                '<p class="notice">Zur fachlichen Abnahme durch Lino. Bitte besonders Sprechweise, Verständlichkeit und echte Verwechslungen beurteilen.</p></header>'
                '<nav aria-label="Die 25 Symbole">' + ''.join(links) + '</nav><main>' + ''.join(cards) + '</main></body></html>')
    return document.encode(), ("\n\n".join(markdown) + "\n").encode()


def main():
    (ROOT / "symbole-v3.json").write_bytes(build_bytes())
    metrics = validate()
    page, markdown = sample_bytes()
    (ROOT / "sample-48.html").write_bytes(page)
    (ROOT / "sample-48.md").write_bytes(markdown)
    print(f"Built V3: {metrics['structured']} structured, {metrics['legacy']} legacy; bilingual HTML and Markdown samples.")


if __name__ == "__main__":
    main()
