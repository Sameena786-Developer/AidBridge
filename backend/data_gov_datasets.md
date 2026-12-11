# data.gov.in datasets for AidBridge

Status: **not yet tested with an API key.** Each ID below was read from the
official dataset page on 2026-12-11. An ID is only marked ready after
`backend/check_datagov.py <id>` returns `[OK]` with your key.

Put the IDs you want in `backend/.env`:

```
DATAGOV_RESOURCE_IDS=<id1>,<id2>,<id3>
```

## Important limit
data.gov.in holds scheme **statistics** (funds released, beneficiaries, counts).
It does not hold scheme eligibility rules. Scheme rules come from the official
scheme pages that Tavily finds. AidBridge shows the dataset rows as they are and
never turns a row into an eligibility claim.

## Candidates

| Category | Dataset | Resource ID |
|---|---|---|
| Farmer welfare | Year-wise farmer applications insured and claims paid under PMFBY | `26b17caf-6d85-4bb9-bf77-c89f37bc84e2` |
| Farmer welfare | State/UT-wise PM-KISAN beneficiaries and amount released | see `https://data.gov.in/resource/stateut-wise-details-beneficiaries-and-amount-released-benefited-under-pradhan-mantri` |
| Student scholarship | Year-wise scholarships awarded, 2016-17 to 2021-22 | `5b69db80-d137-4b5b-b427-b9ddb1e88471` |
| Student scholarship | State/UT-wise beneficiaries under Padho Pardesh and MANF | `a6aedd35-a67f-45aa-bdc2-c9f8a7f3479b` |
| Women welfare | State/UT-wise rate of women participation in MGNREGS, 2019-20 to 2023-24 | `655684a3-bd09-4ac8-8b95-3d5e2ee3657f` |
| Women welfare | SC/ST and women beneficiaries under Stand Up India | `7bb5eb25-129e-4991-b285-04163ffe57cb` |
| Employment | Scheme-wise funds released under Ministry of Skill Development schemes | `a1a607a0-31f5-4ee7-b336-182e622d2f50` |
| Employment | MGNREGS works completed, persondays and funds released | `d10bc647-a993-41b1-9801-1d659f1e6a72` |
| Financial assistance | State/UT-wise houses acquired by beneficiaries under PMAY-U CLSS | `bbd96438-0989-4a23-8304-f5ddbdee809f` |
| Financial assistance | State-wise funds and beneficiaries under NSTFDC schemes | `fb1e7cc9-1cbe-458f-8ce0-e72742db15c7` |
| State-specific | State/UT-wise funds for SC, ST and other disadvantaged groups | `4b6c2db6-76aa-48f6-b87f-4c8288bcc265` |

The PM-KISAN row has no resource ID in its page text, so open the page and copy
the ID from the API tab. Do not guess it.

## State filter
`DATAGOV_STATE_FIELD` must be the exact column name in the dataset, for example
`States/UTs` or `State/UT`. Column names differ between datasets, so set it only
when every configured dataset has the same column. If a dataset rejects the
filter (HTTP 400), AidBridge retries without it and shows all states.
