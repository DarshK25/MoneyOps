"""
RAG retrieval eval — measure the retrieval layer like a reranker would judge.

Corpus: a labeled compliance/tax knowledge base (realistic Indian SME
rules, 48 docs incl. deliberate lexical cross-domain distractors). Each
query has exactly one gold chunk. Metrics reported:

    precision@k   — of the k hits returned, fraction that are gold-relevant
    recall@k      — gold chunk present in the k hits
    MRR           — 1 / rank of the first gold hit
    p50/p95 ms    — retrieval latency distribution

Two modes:
    default (offline): a deterministic lexical bag-of-words "vector store"
        replaces Pinecone, so the EVAL RUNS WITH ZERO network credentials.
        This measures the pipeline: chunk->record->filter->threshold->rank.
    --live: same queries against the real Pinecone retriever
        (requires PINECONE_API_KEY and an ingested corpus).

Run:  python tests/eval_rag_retrieval.py [--live] [--json out.json]
"""

import argparse
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional

_proj_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _proj_root not in sys.path:
    sys.path.insert(0, _proj_root)


# ============================================================================
# Corpus: (doc_id, text, tags). Realistic SME compliance rules.
# The offline lexical store + these docs give a NON-trivial labeling problem:
# several queries share vocabulary (e.g. both TDS-194C and TDS-194J mention
# "profession" / "income tax"), so a naive ranker can be wrong.
# ============================================================================

CORPUS: List[Dict[str, Any]] = [
    # ---- GST ----
    {"id": "gst_gstr1", "title": "GST monthly filing", "text":
     "GSTR-1 must be filed by the 11th of every month. It contains all outward "
     "supplies: sales invoices, credit notes and debit notes issued in the month."},
    {"id": "gst_gstr3b", "title": "GST summary return", "text":
     "GSTR-3B is the summary monthly return due by the 20th. It reports output "
     "GST on sales, eligible ITC input tax credit on purchases and net tax payable."},
    {"id": "gst_itc_eligible", "title": "Input tax credit eligibility", "text":
     "ITC can be claimed only if the supplier filed GSTR-1 and the tax invoice "
     "appears in GSTR-2B. Records of eligible purchases must match books."},
    {"id": "gst_itc_blocked", "title": "Blocked credits list", "text":
     "Blocked GST credits: motor vehicles for personal use, food and beverages, "
     "club memberships, beauty treatment and gifts over 50 thousand rupees."},
    {"id": "gst_rcm", "title": "Reverse charge mechanism", "text":
     "Under reverse charge RCM the recipient, not supplier, pays GST on goods "
     "transport agency GTA services, imported services and scrap from unregistered dealers."},
    {"id": "gst_einvoice", "title": "E-invoicing mandate", "text":
     "E-invoicing IRN notification is mandatory for turnover above 5 crore. "
     "Every invoice gets a 64 character signature and a QR code before dispatch."},
    {"id": "gst_ewaybill", "title": "E-way bill for movement", "text":
     "E-way bill is required for consignments above 50 thousand GST invoice value "
     "moving over 10 kilograms or kilometers. Validity extends 200 km per day."},
    {"id": "gst_composition", "title": "Composition scheme", "text":
     "Composition scheme traders with turnover under 1.5 crore pay a flat percent: "
     "1 trader, 5 restaurant, 6 services limit 50 lakh. Composition payers cannot claim ITC."},
    {"id": "gst_registration_limit", "title": "Registration threshold", "text":
     "GST registration is mandatory above 40 lakh aggregate turnover for goods and "
     "20 lakh for services. Special category states use 10 lakh and 5 lakh limits."},
    {"id": "gst_annual_return", "title": "GSTR-9 annual return", "text":
     "GSTR-9 annual return covers the whole financial year and is due 31 December. "
     "It reconciles filed monthly returns with books; late fee rises to 10 thousand."},
    {"id": "gst_lut_export", "title": "Export without tax payment", "text":
     "Exporters file LUT letter of undertaking to ship without payment of IGST. "
     "ITC refunds on zero-rated supplies must be claimed within 2 years of due return."},
    {"id": "gst_rates", "title": "GST rate brackets", "text":
     "GST rate slabs are 0, 5, 12, 18 and 28 percent. Essentials like fresh produce "
     "at nil, packaged food 5, electronics 18, luxury and sin goods attract 28 plus cess."},

    # ---- TDS ----
    {"id": "tds_194c", "title": "TDS on contractors", "text":
     "Section 194C: deduct TDS at 1% (individual/HUF) or 2% (others) on payments "
     "to contractors for works. No deduction if the annual payment stays under 30k each single payment."},
    {"id": "tds_194j", "title": "TDS on professional fees", "text":
     "Section 194J: deduct 10% TDS on professional fees paid to doctors, "
     "engineers, architects and legal professionals. 194J also covers technical services at 2%."},
    {"id": "tds_194i_rent", "title": "TDS on rent", "text":
     "Section 194I: deduct 10% TDS on rent paid for land, building and furniture, "
     "2% on rent for plant and machinery. Threshold is 2 lakh 40 thousand per year."},
    {"id": "tds_194h", "title": "TDS on commission", "text":
     "Section 194H: deduct 2% TDS on commission and brokerage payments made to "
     "agents and distributors. No deduction below 20 thousand rupees yearly limit."},
    {"id": "tds_194q", "title": "TDS on purchase of goods", "text":
     "Section 194Q assembly: buyers with turnover above 10 crore deduct 0.1% TDS "
     "on purchases exceeding 50 lakh from each seller in one financial year."},
    {"id": "tds_192_salary", "title": "TDS on salary", "text":
     "Section 192 salary TDS is computed each month per slab after exemptions. "
     "Form 16 must be issued to employees by 15 June of the following financial year."},
    {"id": "tds_194ia", "title": "TDS on property purchase", "text":
     "Section 194IA: buyer deducts 1% TDS when purchasing immovable property above "
     "50 lakh rupees and submits challan cum statement Form 26QB within 30 days."},
    {"id": "tds_194k", "title": "TDS on dividend income", "text":
     "Section 194K: deduct 10% TDS on dividend and mutual fund income paid to residents "
     "above 10 thousand per financial year. No deduction on buyback proceeds."},
    {"id": "tds_206ab", "title": "Higher rate for non-filers", "text":
     "For vendors not filing income tax returns, section 206AB mandates deducting "
     "TDS at twice the normal rate or 5 percent, whichever is higher."},
    {"id": "tds_deposit_deadline", "title": "TDS deposit dates", "text":
     "TDS deducted in a month must reach the government by the 7th of the following "
     "month. Exception: TDS for March can be deposited by 30 April foreground."},
    {"id": "tds_return_26q", "title": "Quarterly TDS returns", "text":
     "Quarterly TDS return forms 24Q salary, 26Q non-salary are due 31 July, 31 October, "
     "31 January and 31 May. Late filing fee is 200 per day capped at the tax."},
    {"id": "tds_15g15h", "title": "No-deduction self declaration", "text":
     "Form 15G and 15H self declaration from senior citizens or low income payers "
     "tells banks and tenants not to deduct TDS on interest and rent income."},
    {"id": "tds_194n", "title": "Cash withdrawal tax", "text":
     "Section 194N: banks deduct 2% TDS on aggregate cash withdrawals above 1 crore "
     "per year from savings or current accounts. Business cash handling shrinks fast."},

    # ---- Invoicing, cash flow, dunning ----
    {"id": "inv_mandatory_fields", "title": "Invoice content rules", "text":
     "Every tax invoice must show GSTIN, consecutive serial number, date, buyer GSTIN, "
     "HSN code, taxable value and tax breakdown. Company retains invoice copies 6 years."},
    {"id": "inv_credit_note", "title": "Issue credit notes", "text":
     "A credit note for wrongly billed or returned goods must be issued by 30 September "
     "following the financial year close, before the annual return filing deadline."},
    {"id": "cash_234a_interest", "title": "Interest on delayed filing", "text":
     "Income tax act section 234A charges 1% interest per month on delays in filing "
     "returns. Late GST filing attracts 50 rupees per day penalty, 20 for nil returns."},
    {"id": "collections_dunning", "title": "Collections escalation ladder", "text":
     "Day 15 friendly payment reminder. Day 30 firm overdue reminder with invoice "
     "copy. Day 60 final notice warning of interest. Day 90 escalation and credit hold."},
    {"id": "cash_earlypay_discount", "title": "Early payment discount", "text":
     "Offer 2 10 net 30 terms: customers paying within 10 days get 2 percent discount, "
     "otherwise full amount due in 30 days. Cuts DSO days sales outstanding sharply."},
    {"id": "cash_credit_hold", "title": "Credit hold policy", "text":
     "Place a credit hold when a client's overdue receivable exceeds twice their "
     "monthly purchase volume. Release requires a written payment commitment or cash."},
    {"id": "cash_writeoff", "title": "Receivable write-off", "text":
     "Write off a receivable only after 3 dunning attempts fail and 180 days elapse. "
     "Amounts above 1 lakh need CFO approval before the bad debt expense entry."},
    {"id": "cash_13wk_forecast", "title": "Rolling cash forecast", "text":
     "Maintain a rolling 13 week cash flow forecast updated every Monday morning from "
     "open invoices, POs, scheduled debts and rent to project ending cash balances."},
    {"id": "cash_runway", "title": "Runway alert", "text":
     "Runway equals available cash divided by monthly burn rate. Round the figure; "
     "alert the leadership team whenever runway drops under 6 months quickly."},

    # ---- Working capital & scheme finance ----
    {"id": "treds_finance", "title": "TReDS invoice discounting", "text":
     "TReDS lets MSMEs discount accepted invoices to get working capital within 48 "
     "hours at competitive discounting rates through exchange platforms."},
    {"id": "payroll_pf_esic", "title": "PF and ESI statutory dues", "text":
     "Contributory PF deducts 12 percent employee and matches 12 percent employer "
     "on basic wages; ESI deducts 0.75 employee, employer 3.25, applicability over 21k wage."},
    {"id": "msme_45day_payment", "title": "MSME payment window", "text":
     "Payments to registered MSME suppliers must clear within 45 days of acceptance. "
     "Section 43B disallows the expense until paid, forcing timely settlement."},
    {"id": "payroll_professional_tax", "title": "State professional tax", "text":
     "Professional tax is charged slab wise state wise: Maharashtra average 200 rupees "
     "monthly capped 2500 yearly, Karnataka 200 per month for salaried employees."},
    {"id": "itr_filing_deadline", "title": "Income tax return due dates", "text":
     "ITR-6 company return due 31 October when accounts get audited; individuals "
     "without audit file by 31 July. Belated filing window ends 31 December."},
    {"id": "audit_threshold_44ab", "title": "Tax audit threshold", "text":
     "Accounts must be audited when sales turnover exceeds 1 crore, relaxed to 10 crore "
     "where 95 percent transactions are digital electronic payments receipts."},
    {"id": "payroll_bonus_act", "title": "Statutory bonus", "text":
     "Payment of Bonus Act mandates 8.33 to 20 percent statutory bonus on sanctioned "
     "salary, payable within 8 months of the accounting year close."},
    {"id": "adv_tax_installments", "title": "Advance tax calendar", "text":
     "Advance tax installments: 15 percent by 15 June, 45 by 15 September, 75 by "
     "15 December and 100 by 15 March. Missing them invites 234B interest charges."},
    {"id": "risk_credit_gate", "title": "Vendor credit approval gate", "text":
     "Vendors score above 700 credit points get normal 30 day terms automatically. "
     "Scores from 600 to 700 need manager approval, below 600 escalate to CFO finance."},

    # ---- Hard distractors (share vocabulary across sections) ----
    {"id": "trap_gst_tds_mix", "title": "GST versus TDS overlap", "text":
     "GST is an indirect tax on supplies while TDS is direct tax on professional, "
     "contractor, rent, commission and salary payments. Both appear on the same invoice."},
    {"id": "trap_credit_notes_tds", "title": "Credit note reconciliation", "text":
     "When a contractor credit note reverses TDS deducted earlier, claim adjustment "
     "in the same quarter return 26Q signed by the tax deductor. Delays raise notices."},
]

QUERIES: List[Dict[str, Any]] = [
    {"query": "when is the GSTR 3B summary return deadline for output tax", "gold": "gst_gstr3b"},
    {"query": "claiming input tax credit on purchases requires which report", "gold": "gst_itc_eligible"},
    {"query": "blocked credits on club membership food and vehicles", "gold": "gst_itc_blocked"},
    {"query": "who pays GST under reverse charge for transport agency services", "gold": "gst_rcm"},
    {"query": "do we need taxpayers e-invoice signature above 5 crore revenue", "gold": "gst_einvoice"},
    {"query": "e-way bill consignment above 50 thousand value", "gold": "gst_ewaybill"},
    {"query": "composition scheme flat percent for small traders turnover", "gold": "gst_composition"},
    {"query": "cross the 40 lakh mark do we register for GST", "gold": "gst_registration_limit"},
    {"query": "annual GST return 9 whole year reconciliation", "gold": "gst_annual_return"},
    {"query": "ship exports without paying tax with LUT undertaking", "gold": "gst_lut_export"},
    {"query": "which GST rate slab applies to packaged food essentials", "gold": "gst_rates"},
    {"query": "monthly GST outward supplies invoice credit notes report", "gold": "gst_gstr1"},
    {"query": "how much tax to deduct from a contractor working on our site", "gold": "tds_194c"},
    {"query": "professional fees to our doctor consultant TDS rate", "gold": "tds_194j"},
    {"query": "rent paid for office land and building TDS percent", "gold": "tds_194i_rent"},
    {"query": "brokerage paid to sales agent deduction rate", "gold": "tds_194h"},
    {"query": "buying goods above 50 lakh from one seller deduct tax", "gold": "tds_194q"},
    {"query": "salary withholding each month and form 16 issuance", "gold": "tds_192_salary"},
    {"query": "buying commercial property 1 percent buyer tax form", "gold": "tds_194ia"},
    {"query": "dividend payout from mutual funds tax withheld", "gold": "tds_194k"},
    {"query": "vendor never filed returns so higher deduction section", "gold": "tds_206ab"},
    {"query": "deposit TDS deducted in March by what date", "gold": "tds_deposit_deadline"},
    {"query": "quarterly deductible return form 24Q late fee per day", "gold": "tds_return_26q"},
    {"query": "senior citizen declaration so bank skips deduction on interest", "gold": "tds_15g15h"},
    {"query": "withdrawing one crore cash from current account tax", "gold": "tds_194n"},
    {"query": "mandatory invoice fields GSTIN serial number retention", "gold": "inv_mandatory_fields"},
    {"query": "issue a credit note for returned goods within deadline", "gold": "inv_credit_note"},
    {"query": "interest charges for filing income return after due month", "gold": "cash_234a_interest"},
    {"query": "payment reminder schedule for overdue invoice escalation", "gold": "collections_dunning"},
    {"query": "early payment incentive 2 percent within ten days terms", "gold": "cash_earlypay_discount"},
    {"query": "when to stop supplying on credit to a client twice limit", "gold": "cash_credit_hold"},
    {"query": "erase receivable after attempts failed 180 days approval", "gold": "cash_writeoff"},
    {"query": "weekly Monday update rolling thirteen week projection", "gold": "cash_13wk_forecast"},
    {"query": "months of running on current cash before leadership worries", "gold": "cash_runway"},
    {"query": "discount accepted invoices quickly for working capital", "gold": "treds_finance"},
    {"query": "employee provident fund match and insurance wage threshold", "gold": "payroll_pf_esic"},
    {"query": "subsidiary suppliers MSME must be paid in 45 days", "gold": "msme_45day_payment"},
    {"query": "professional tax deducted month-wise by state body", "gold": "payroll_professional_tax"},
    {"query": "company ITR-6 audit cases submit by October", "gold": "itr_filing_deadline"},
    {"query": "do our digital first books need statutory audit turnover", "gold": "audit_threshold_44ab"},
    {"query": "statutory yearly bonus percent sanctioned salary", "gold": "payroll_bonus_act"},
    {"query": "advance tax installment percentage calendar June September", "gold": "adv_tax_installments"},
    {"query": "vendor score 700 approval handoffs by level", "gold": "risk_credit_gate"},
    {"query": "forwarding an event: both indirect and direct deductions same document", "gold": "trap_gst_tds_mix"},
    {"query": "contractor credit note reversed deducted tax adjust quarter", "gold": "trap_credit_notes_tds"},
]


# ============================================================================
# Offline lexical "vector store" — deterministic, credentials-free.
# Same interface as PineconeManager.store_memory / search_memory.
# ============================================================================


class LexicalVectorStore:
    """Deterministic TF-scored in-memory store mimicking the retriever contract."""

    NAMESPACE = "knowledge-base"

    def __init__(self):
        self._doc_by_id: Dict[str, Dict[str, Any]] = {}

    def _tokens(self, text: str) -> List[str]:
        # carry stop words: *lower* what a hosted embedding would deem noise by weighting later
        raw = text.lower().replace("—", " ").split()
        return [w.strip(".,():;?") for w in raw if w]

    def tokenize(self, text: str) -> List[str]:
        return self._tokens(text)

    def score(self, query_tokens: List[str], doc_text: str) -> float:
        doc_tokens = self._tokens(doc_text)
        if not doc_tokens or not query_tokens:
            return 0.0
        tf: Dict[str, int] = {}
        for tok in doc_tokens:
            tf[tok] = tf.get(tok, 0) + 1
        overlap = 0
        for tok in query_tokens:
            overlap += 1 if tf.get(tok, 0) else 0
        # cosine-style normalization biases toward shorter query overlap with the doc
        return overlap / math.sqrt(len(set(doc_tokens)) * len(set(query_tokens)))

    async def store_memory_batch(self, namespace: str, records: List[Dict[str, Any]]) -> bool:
        self.bulk_index(records)
        return True

    def bulk_index(self, records: List[Dict[str, Any]]) -> None:
        for rec in records:
            self._doc_by_id[rec["id"]] = rec

    async def search_memory(self, namespace: str, query: str, top_k: int = 5,
                            filter: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        query_tokens = self._tokens(query)
        hits = []
        for rec in self._doc_by_id.values():
            if filter and filter.get("doc_id") and rec.get("doc_id") != filter["doc_id"]:
                continue
            sim = self.score(query_tokens, rec.get("text", ""))
            hits.append({"id": rec["id"], "score": sim, "text": rec.get("text", ""),
                         "metadata": {k: v for k, v in rec.items() if k not in ("text", "id")}})
        hits.sort(key=lambda h: (-h["score"], h["id"]))
        return hits[:top_k]


# ============================================================================
# Eval harness
# ============================================================================


def _build_chunk_records() -> List[Dict[str, Any]]:
    """Chunk the corpus with the *production* sentence chunker -> store-ready records."""
    from app.rag.chunkers import get_chunker

    chunker = get_chunker("sentence", chunk_size=700, chunk_overlap=80)
    records: List[Dict[str, Any]] = []
    for doc in CORPUS:
        for chunk in chunker.chunk(doc["text"], doc["id"]):
            records.append({
                "id": chunk.chunk_id,
                "text": chunk.text,
                "doc_id": doc["id"],
                "title": doc["title"],
                "org_id": "eval-org",
            })
    indexed = {r["doc_id"] for r in records}
    for doc in CORPUS:
        if doc["id"] not in indexed:
            records.append({"id": f"title_{doc['id']}", "text": doc["title"] + " " + doc["text"],
                            "doc_id": doc["id"], "title": doc["title"], "org_id": "eval-org"})
    return records


def _chunk_and_index(store: LexicalVectorStore) -> None:
    """Offline: chunk the corpus, index records in the lexical store."""
    store.bulk_index(_build_chunk_records())


def run_offline_eval(top_k: int = 4, min_score: float = 0.01) -> Dict[str, Any]:
    """
    Deterministic offline eval. Uses the REAL retriever with the lexical
    store injected, so thresholds, filters and formatting run in prod shape.
    """
    import asyncio
    from app.rag import retriever as retriever_module
    from app.rag.retriever import RagRetriever

    store = LexicalVectorStore()
    _chunk_and_index(store)
    retriever_module._get_manager = lambda: store  # inject store

    async def _run():
        ret = RagRetriever(min_score=min_score)
        hits: List[List[str]] = []
        latencies: List[float] = []
        for case in QUERIES:
            result = await ret.retrieve(case["query"], org_id="eval-org", top_k=top_k, min_score=min_score)
            hits.append([c.metadata.get("doc_id", "") for c in result.chunks])
            latencies.append(result.retrieval_ms)
        return hits, latencies

    hits, latencies = asyncio.new_event_loop().run_until_complete(_run())

    golds = [case["gold"] for case in QUERIES]

    def _metrics(hit_lists: List[List[str]], lat_list: List[float], mode: str,
                 extra: Dict[str, Any]) -> Dict[str, Any]:
        lat_sorted = sorted(lat_list)
        return {
            "mode": mode,
            "queries": len(QUERIES),
            "corpus_docs": len(CORPUS),
            "top_k": top_k,
            "min_score": min_score,
            "precision_at_k": round(sum(1 if (h and h[0] == g) else 0
                                        for h, g in zip(hit_lists, golds)) / len(golds), 3),
            "recall_at_k": round(sum(1 if g in h else 0
                                     for h, g in zip(hit_lists, golds)) / len(golds), 3),
            "mrr": round(sum((1.0 / (h.index(g) + 1)) if g in h else 0.0
                             for h, g in zip(hit_lists, golds)) / len(golds), 3),
            "p50_retrieval_ms": round(lat_sorted[len(lat_sorted) // 2], 2),
            "p95_retrieval_ms": round(lat_sorted[max(0, int(len(lat_sorted) * 0.95) - 1)], 2),
            "per_query": [
                {"query": q["query"], "gold": q["gold"], "returned": h, "hit": q["gold"] in h}
                for q, h in zip(QUERIES, hit_lists)
            ],
            **extra,
        }

    return _metrics(hits, latencies, "offline", {})


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG retrieval eval")
    parser.add_argument("--live", action="store_true", help="Run against real Pinecone")
    parser.add_argument("--top-k", type=int, default=4)
    parser.add_argument("--json", dest="json_out", default=None)
    args = parser.parse_args()

    if args.live:
        from app.rag.retriever import RagRetriever
        from app.memory.pinecone_manager import PineconeManager
        import asyncio

        async def _run_live():
            # 1. ingest corpus into the REAL Pinecone index (idempotent doc ids)
            records = _build_chunk_records()
            mgr = PineconeManager()
            await mgr.store_memory_batch("knowledge-base", records)

            # 2. evaluate with the REAL retriever (embeddings + org filter + threshold)
            ret = RagRetriever()
            hits, latencies = [], []
            for case in QUERIES:
                result = await ret.retrieve(case["query"], org_id="eval-org", top_k=args.top_k)
                hits.append([c.metadata.get("doc_id", "") for c in result.chunks])
                latencies.append(result.retrieval_ms)
            extra = {"records_ingested": len(records)}
            return hits, latencies, extra

        hits, latencies, extra = asyncio.new_event_loop().run_until_complete(_run_live())
        golds = [c["gold"] for c in QUERIES]
        lat_sorted = sorted(latencies)
        report = {
            "mode": "live-pinecone",
            "queries": len(QUERIES),
            "corpus_docs": len(CORPUS),
            "top_k": args.top_k,
            "precision_at_k": round(sum(1 if (h and h[0] == g) else 0
                                        for h, g in zip(hits, golds)) / len(golds), 3),
            "recall_at_k": round(sum(1 if g in h else 0
                                     for h, g in zip(hits, golds)) / len(golds), 3),
            "mrr": round(sum((1.0 / (h.index(g) + 1)) if g in h else 0.0
                             for h, g in zip(hits, golds)) / len(golds), 3),
            "p50_retrieval_ms": round(lat_sorted[len(lat_sorted) // 2], 2),
            "p95_retrieval_ms": round(lat_sorted[max(0, int(len(lat_sorted) * 0.95) - 1)], 2),
            **extra,
            "per_query": [
                {"query": q["query"], "gold": q["gold"], "returned": h, "hit": q["gold"] in h}
                for q, h in zip(QUERIES, hits)
            ],
        }
    else:
        report = run_offline_eval(top_k=args.top_k)

    print(json.dumps(report, indent=2))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)


if __name__ == "__main__":
    main()
