"""Render a local, standalone DPWH recorded-amount comparison to standard output.

Supply two exact sealed edition directories. Keep the HTML in a private folder
outside the releases. Neither the operator's dashboard nor either edition is
modified. No report, database or active release pointer is accepted as input.
"""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys

if not __package__:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.audit_dpwh_edition_amounts import audit_dpwh_edition_amounts


_ROLES = {"abc_php": "Approved budget (ABC)", "contract_cost_php": "Recorded contract cost"}
_CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f4f6f5;color:#162822;font:1rem/1.55 system-ui,sans-serif}
main,#printDossier{max-width:56rem;margin:auto;padding:clamp(1rem,4vw,2.5rem);overflow-wrap:anywhere}
header,section{margin:0 0 1.3rem}
section{background:white;border:1px solid #c4d1c9;border-radius:.6rem;padding:1rem}
.eyebrow{color:#305b49;font-size:.84rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase}
h1,h2,h3,p{margin:.3rem 0 .75rem} h1{font-size:clamp(1.6rem,4vw,2.35rem);line-height:1.15} h2{font-size:1.22rem}
label,dt{display:block;font-weight:650} dd{margin:0 0 .6rem}
input,select,button{width:100%;max-width:100%;font:inherit;padding:.65rem;margin:.15rem 0 .7rem;border:1px solid #687c71;border-radius:.35rem}
button{width:auto;background:#195e48;color:white;cursor:pointer}button:disabled{background:#e3e8e5;color:#475951;cursor:default}
:focus-visible{outline:3px solid #946100;outline-offset:2px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{border-bottom:1px solid #c8d4cc;padding:.3rem;text-align:right}th:first-child{text-align:left}
code{font-size:.88em;overflow-wrap:anywhere}#printDossier{display:none}
@media print{body{background:white;color:black}main{display:none!important}#printDossier{display:block!important;padding:0;max-width:none}#printDossier section{border:0;padding:0}h2,dt{break-after:avoid}dd{break-inside:avoid}}
"""
_JS = """
"use strict";
(() => {
  const byId = id => document.getElementById(id);
  const rows = JSON.parse(byId("leadData").textContent);
  const search = byId("leadSearch"), select = byId("leadSelect"), button = byId("printSelected");
  const roles = {abc_php:"Approved budget (ABC)", contract_cost_php:"Recorded contract cost"};
  const selected = new Map();
  const make = (tag,text) => {const e=document.createElement(tag);e.textContent=text;return e;};
  const neutral = () => byId("printDossier").replaceChildren(make("p","No comparison selected for printing."));
  function facts(row) {
    const dl = document.createElement("dl");
    for (const [k,v] of [["Contract key",row[0]],["Amount field",roles[row[1]]+" ("+row[1]+")"],
        ["Left recorded amount",row[2]],["Right recorded amount",row[3]],["Difference (right minus left)",row[4]]]) {
      dl.append(make("dt",k),make("dd",v));
    }
    return dl;
  }
  function refresh() {
    neutral();
    const row = selected.get(select.value);
    button.disabled = !row;
    byId("leadDetail").replaceChildren(row ? facts(row) : make("p","No comparison selected."));
  }
  function filter() {
    const query = search.value.trim().toLowerCase();
    const options = document.createDocumentFragment();
    options.append(new Option("Choose a contract and amount field",""));
    selected.clear();
    rows.forEach((row,i) => {
      const label = row[0]+" | "+roles[row[1]]+" ("+row[1]+")";
      if (!label.toLowerCase().includes(query)) return;
      const key = String(i); selected.set(key,row); options.append(new Option(label,key));
    });
    select.replaceChildren(options); select.value=""; select.disabled = !selected.size;
    byId("filterStatus").textContent=selected.size+" of "+rows.length+" amount differences shown.";
    refresh();
  }
  search.addEventListener("input",filter);
  select.addEventListener("change",refresh);
  button.addEventListener("click",() => {
    const row = selected.get(select.value); if (!row) {neutral();return;}
    const pair = byId("editionPair").cloneNode(true); pair.removeAttribute("id");
    byId("printDossier").replaceChildren(make("h1","DPWH recorded amount comparison"),facts(row),pair,
      make("p",byId("limitations").textContent));
    try { window.print(); } finally { neutral(); }
  });
  window.addEventListener("afterprint",neutral);
  filter();
})();
"""


def _cents(value: str) -> int:
    # Values come only from the verified audit's fixed two-place strings.
    return int(value.replace(".", ""))


def _peso(cents: int, signed: bool = False) -> str:
    sign = "-" if cents < 0 else "+" if signed else ""
    whole, fraction = divmod(abs(cents), 100)
    return f"{sign}\u20b1{whole:,}.{fraction:02d}"


def _hash_source(text: str) -> str:
    return "'sha256-" + b64encode(sha256(text.encode("ascii")).digest()).decode("ascii") + "'"


def render_dpwh_edition_amounts(left: Path | str, right: Path | str) -> str:
    """Return ASCII HTML computed directly from the verified pair, not supplied JSON."""
    report = audit_dpwh_edition_amounts(left, right)
    rows = []
    for lead in report["leads"]:
        a, b = _cents(lead["left"]), _cents(lead["right"])
        rows.append([lead["case_key"], lead["field"], _peso(a), _peso(b), _peso(b-a, True)])
    payload = json.dumps(rows, ensure_ascii=True, separators=(",", ":")).replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    coverage = report["coverage"]
    status = "Same snapshot; these are not independent observations." if report["same_snapshot"] else "Different snapshots; the supplied sides do not establish chronology."
    identities = "".join(
        f"<dt>{side.title()} {label}</dt><dd><code>{escape(report[side][key])}</code></dd>"
        for side in ("left", "right") for label, key in (("release ID", "release_id"), ("snapshot ID", "snapshot_id"))
    )
    field_rows = []
    assessed = 0
    unknown = 0
    for field, label in _ROLES.items():
        counts = coverage["fields"][field]
        assessed += counts["same"] + counts["changed"]
        unknown += counts["unknown"]
        field_rows.append(f'<tr><th scope="row">{label}</th>' + "".join(f"<td>{counts[k]}</td>" for k in ("same","changed","unknown")) + "</tr>")
    if rows:
        outcome = f"{len(rows)} recorded amount difference(s) available for review."
    elif not assessed:
        outcome = "No comparable amount pairs. There is no assessed result for either field."
    elif unknown:
        outcome = "No differences among comparable amounts. Some matched amounts could not be assessed."
    else:
        outcome = "No differences among comparable amounts. This is not a conclusion about other contracts or fields."
    side_counts = " ".join(
        f'{s.title()}: {coverage[s]["rows"]} rows, {coverage[s]["invalid_id_rows"]} invalid ID rows, {coverage[s]["duplicate_ids"]} duplicate IDs.'
        for s in ("left","right")
    )
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
              f"style-src {_hash_source(_CSS)}; script-src {_hash_source(_JS)}")
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{policy}">
<title>DPWH recorded amount comparison</title><style>{_CSS}</style></head><body><main>
<header><p class="eyebrow">Bantay Kontrata | Offline audit report</p><h1>DPWH recorded amount comparison</h1>
<p>Compare the same amount field for the same contract across two sealed editions. This report is separate from the dashboard.</p></header>
<section><h2>Review a difference</h2><p>{outcome}</p>
<label for="leadSearch">Find a contract or amount field</label><input id="leadSearch" type="search" autocomplete="off" spellcheck="false">
<label for="leadSelect">Contract and amount field</label><select id="leadSelect" disabled></select>
<p id="filterStatus" role="status"></p><div id="leadDetail" aria-live="polite"><p>No comparison selected.</p></div>
<button type="button" id="printSelected" disabled>Print selected comparison</button>
<noscript><p>Enable JavaScript to select and print an individual difference. Coverage and edition IDs are shown below.</p></noscript></section>
<section id="coverage"><h2>What was compared</h2><p>{coverage["matched_ids"]} exact unique contract IDs matched. Counts below are per amount field, not independent contracts.</p>
<table><caption>Recorded field comparisons</caption><thead><tr><th scope="col">Field</th><th scope="col">Same</th><th scope="col">Changed</th><th scope="col">Unknown</th></tr></thead><tbody>{"".join(field_rows)}</tbody></table>
<p>{side_counts} Left-only IDs: {coverage["left_only_ids"]}. Right-only IDs: {coverage["right_only_ids"]}. Ambiguous shared IDs: {coverage["ambiguous_shared_ids"]}.</p>
<p>Unmatched or ambiguous IDs are not compared. Missing or unusable amounts are unknown, not zero or evidence of no change.</p></section>
<section id="editionPair"><h2>Supplied editions</h2><p>{status}</p><dl>{identities}</dl></section>
<section><h2>What to verify</h2><p id="limitations">{escape(report["limitations"])} The seal identifies a saved edition; it does not authenticate the underlying document.</p></section>
</main><div id="printDossier"><p>No comparison selected for printing.</p></div>
<script id="leadData" type="application/json">{payload}</script><script>{_JS}</script></body></html>"""
    return doc.encode("ascii", "xmlcharrefreplace").decode("ascii")


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Supply exactly one --left DIR and one --right DIR.\n")


def main(argv: list[str] | None = None) -> None:
    parser = _Parser(description=__doc__, allow_abbrev=False)
    for side in ("left", "right"):
        parser.add_argument("--" + side, required=True, type=Path, action="append", metavar="DIR")
    args = parser.parse_args(argv)
    if len(args.left) != 1 or len(args.right) != 1:
        parser.error("Duplicate side.")
    try:
        document = render_dpwh_edition_amounts(args.left[0], args.right[0])
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(document)


if __name__ == "__main__":
    main()
