"""Seed the tickers table with 18 well-known equities across US, IN, and UK markets.

Coverage:
  - 6 US tickers  : NVDA, AAPL, MSFT, GOOGL, META, AMZN
  - 6 India tickers: RELIANCE.NS, TCS.NS, INFY.NS, HDFCBANK.NS, WIPRO.NS, ICICIBANK.NS
  - 6 UK tickers  : ULVR.L, HSBA.L, BP.L, GSK.L, RIO.L, AZN.L

Seed rows use INSERT ... ON CONFLICT DO NOTHING so this migration is safe to
replay on a database that already contains these rows (e.g. after a restore).

Downgrade removes only the 18 seeded rows; any rows added later are preserved.

Revision: 005_seed_tickers
Down revision: 004_memos_and_citations
"""

from alembic import op
from sqlalchemy import text as sa_text

# ---------------------------------------------------------------------------
# Revision identifiers
# ---------------------------------------------------------------------------
revision: str = "005_seed_tickers"
down_revision: str = "004_memos_and_citations"
branch_labels: str | None = None
depends_on: str | None = None

# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------
_SEED_TICKERS: list[dict[str, str]] = [
    # US
    {"canonical_ticker": "NVDA",          "market": "US", "company_name": "Nvidia",               "sector": "Technology"},
    {"canonical_ticker": "AAPL",          "market": "US", "company_name": "Apple",                "sector": "Technology"},
    {"canonical_ticker": "MSFT",          "market": "US", "company_name": "Microsoft",            "sector": "Technology"},
    {"canonical_ticker": "GOOGL",         "market": "US", "company_name": "Alphabet",             "sector": "Technology"},
    {"canonical_ticker": "META",          "market": "US", "company_name": "Meta Platforms",       "sector": "Technology"},
    {"canonical_ticker": "AMZN",          "market": "US", "company_name": "Amazon",               "sector": "Consumer Discretionary"},
    # India
    {"canonical_ticker": "RELIANCE.NS",   "market": "IN", "company_name": "Reliance Industries",  "sector": "Energy"},
    {"canonical_ticker": "TCS.NS",        "market": "IN", "company_name": "Tata Consultancy Services", "sector": "Technology"},
    {"canonical_ticker": "INFY.NS",       "market": "IN", "company_name": "Infosys",              "sector": "Technology"},
    {"canonical_ticker": "HDFCBANK.NS",   "market": "IN", "company_name": "HDFC Bank",            "sector": "Financials"},
    {"canonical_ticker": "WIPRO.NS",      "market": "IN", "company_name": "Wipro",                "sector": "Technology"},
    {"canonical_ticker": "ICICIBANK.NS",  "market": "IN", "company_name": "ICICI Bank",           "sector": "Financials"},
    # UK
    {"canonical_ticker": "ULVR.L",        "market": "UK", "company_name": "Unilever",             "sector": "Consumer Staples"},
    {"canonical_ticker": "HSBA.L",        "market": "UK", "company_name": "HSBC Holdings",        "sector": "Financials"},
    {"canonical_ticker": "BP.L",          "market": "UK", "company_name": "BP",                   "sector": "Energy"},
    {"canonical_ticker": "GSK.L",         "market": "UK", "company_name": "GSK",                  "sector": "Health Care"},
    {"canonical_ticker": "RIO.L",         "market": "UK", "company_name": "Rio Tinto",            "sector": "Materials"},
    {"canonical_ticker": "AZN.L",         "market": "UK", "company_name": "AstraZeneca",          "sector": "Health Care"},
]

_SEEDED_CANONICAL_TICKERS: list[str] = [row["canonical_ticker"] for row in _SEED_TICKERS]


def upgrade() -> None:
    conn = op.get_bind()
    for row in _SEED_TICKERS:
        conn.execute(
            sa_text(
                "INSERT INTO tickers (canonical_ticker, market, company_name, sector) "
                "VALUES (:canonical_ticker, :market, :company_name, :sector) "
                "ON CONFLICT (canonical_ticker, market) DO NOTHING"
            ),
            {
                "canonical_ticker": row["canonical_ticker"],
                "market": row["market"],
                "company_name": row["company_name"],
                "sector": row["sector"],
            },
        )


def downgrade() -> None:
    # Build a safe IN-list using named params to avoid string interpolation
    conn = op.get_bind()
    placeholders = ", ".join(f":t{i}" for i in range(len(_SEEDED_CANONICAL_TICKERS)))
    params = {f"t{i}": ticker for i, ticker in enumerate(_SEEDED_CANONICAL_TICKERS)}
    conn.execute(
        sa_text(f"DELETE FROM tickers WHERE canonical_ticker IN ({placeholders})"),
        params,
    )
