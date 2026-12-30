Split: test | rows: 258,435 | data: data/processed/features.parquet (md5 1247777ec351a003c54c9e70006b4fcb) | model code rev: e58560fdee81e60308483b6e88fecc86e7e18239 | q = 1.1606

## Point error

| method | mae_views | medae_views | mae_log_ratio |
|---|---|---|---|
| influencer_intel | 60,106.7130 | 1,798.5987 | 0.8604 |
| mean_last5 | 91,091.1607 | 3,130.2000 | 1.0935 |
| median10_base | 62,116.3656 | 1,950.5000 | 0.8663 |

## 80% range coverage

| group | bucket | n | coverage | mean_width |
|---|---|---|---|---|
| all | all | 258435 | 0.7960 | 131,624.1719 |
| history | 5-19 | 3015 | 0.6899 | 463,202.7965 |
| history | 20-99 | 33433 | 0.7756 | 197,197.3316 |
| history | 100+ | 221987 | 0.8005 | 117,244.8749 |
| volatility | low <0.3 | 74861 | 0.7800 | 63,247.3320 |
| volatility | mid 0.3-0.7 | 131180 | 0.8007 | 106,501.4849 |
| volatility | high >0.7 | 52394 | 0.8072 | 292,221.8106 |

LLM-guess baseline: reports/llm_baseline_test.md. Plan backtest: reports/backtest.md.
