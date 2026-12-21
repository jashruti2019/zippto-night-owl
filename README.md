# Zippto Night Owl: are late-night orders making or losing money?

![Each building is a city's average night store. Lit windows are the orders it gets; dark windows are the orders it still needs to break even.](docs/dashboard.png)

**They lose money.** In the 8 weeks since launch, the average night order lost ₹21.52 after rider, packaging and store costs, a total of ₹6.32 lakh. The average day order earned ₹97.17.

**Recommendation:** end free night delivery, pause nights in Gurugram and Hyderabad, and keep Bengaluru and Mumbai on a 4-week trial at the ₹25 fee.

## Links

| What                                 | Where                                                          |
| ------------------------------------ | -------------------------------------------------------------- |
| Live dashboard and ask-the-data chat | https://zippto-night-owl-aagdm3gducfruana9azpkd.streamlit.app/ |
| Report (PDF)                         | [docs/report.pdf](docs/report.pdf)                             |
| CFO memo, 1 page                     | [docs/cfo_memo.pdf](docs/cfo_memo.pdf)                         |
| Answer table with queries            | [outputs/answer_table.md](outputs/answer_table.md)             |

## How to read the picture

Each building is a city's average night store. One window is one order a night. The store breaks even when every window is lit, so Bengaluru is 2 orders short and Gurugram is 25 short. In the live dashboard, change the fee or close stores and watch the windows change.

## Where each requirement is met

| Requirement         | File                                                                                                                               |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| M1 Data quality     | `sql/01_clean.sql`, `outputs/data_quality_log.csv`, `outputs/cleaning_waterfall.csv`, report section 1                             |
| M2 Unit economics   | `sql/02_margin.sql`, `outputs/unit_economics_*.csv`, report section 2                                                              |
| M3 The 12 questions | `sql/questions/q01.sql` to `q12.sql`, `outputs/answer_table.md`                                                                    |
| M4 Experiment       | `experiment()` in `src/analysis.py`, `outputs/experiment_*.csv`, report section 4                                                  |
| M5 Dashboard        | `streamlit_app.py`, `docs/index.html` (source: `src/dashboard_template.html`)                                                      |
| M6 CFO memo         | `docs/cfo_memo.pdf`                                                                                                                |
| M7 AI judgment      | Report section 6                                                                                                                   |
| Bonus               | Daytime spillover, 4-week forecast and 2-store option in report section 7. Chat in `ask_data.py`, its page design in `ask_view.py` |

## Run it

```bash
pip install -r requirements-analysis.txt
python run_all.py            # rebuilds every number, the dashboard and the PDFs
python tests/test_all.py     # recomputes the 12 answers independently

pip install -r requirements.txt
streamlit run streamlit_app.py
```

The PDFs need Google Chrome or Chromium. The browser test also needs Node with Playwright: set `PLAYWRIGHT` to its module path and `CHROME` to the browser.

The chat works without an API key. To let a language model write the SQL instead, set `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` in Streamlit secrets, using any OpenAI-compatible endpoint. The database only accepts reads either way.

## Definitions

- **Night:** orders placed from 00:00 to 04:00 IST. **Since launch:** on or after 28 September 2026.
- **Contribution margin:** 22% × (GMV − discount) + delivery fee − rider − packaging − night store cost.
- **Refunds** count against the original order's city and hour, not the time of the refund.
