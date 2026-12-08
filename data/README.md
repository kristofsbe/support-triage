# Data (all fictional)

| Path | What |
|---|---|
| `brands.json` | Three invented brands — **Noordwind** (heat pumps), **Ardenne Thermique** (gas boilers), **Polderlucht** (ventilation) — with models, error codes, warranty terms and one serial-number rule per brand. Self-contained; also used by the companion demo *claim-intake*. |
| `crm/` | CRM seed: 60 contacts (58 accounts, 5 flagged vulnerable), 91 installations, 43 service contracts, 42 historical tickets. Loaded into the `crm_*` tables by `just seed`. |
| `kb/articles/` | 30 knowledge-base articles (12 NL, 10 FR, 8 EN) with YAML frontmatter; see `kb/README.md`. |
| `demo_emails.jsonl` | The 20-email demo script played by the **Play demo** button (one email every 2 s). |
| `demo_expected.json` | Expected labels for the demo emails. |

## Serial-number rules

Implemented and tested in `backend/app/domain/brands.py` (`python backend/app/domain/brands.py check <serial>`):

| Brand | Format | Check |
|---|---|---|
| Noordwind | `NW-YYWW-NNNNN-C` | mod-11 over the 9 digits with weights 10…2; `C` = (11 − S mod 11) mod 11, `X` for 10 |
| Ardenne Thermique | `AT-PP-YYNNNNNN-L` | Σ digit × position (1…8) mod 23 → letter from `ABCDEFGHJKLMNPRSTUVWXYZ` |
| Polderlucht | `PL-YYYY-NNNNNN-L` | Luhn check digit over the 10 digits |

Names, addresses, e-mail addresses (`.example` domains), phone numbers, companies and brands are invented.
